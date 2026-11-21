"""Translate portable adapter DTOs into one postprocessor view, never importing engines."""

import numpy as np

from fea_backend.domain.contracts import AnalysisModel, RawResult
from fea_backend.domain.models import (
    Frame2DSection,
    Frame3DSection,
    FrameStiffnessModifiers,
    Truss2DSection,
)
from fea_backend.domain.numerics import NativeMemberResult
from fea_backend.domain.spatial_results import SpatialMemberCase, SpatialSubmember
from fea_backend.errors import BackendError
from fea_backend.postprocessing.recovery import MemberView, Observation


def pattern_factors(model: AnalysisModel) -> dict[str, dict[str, float]]:
    result: dict[str, dict[str, float]] = {}
    for case in model.cases:
        row: dict[str, float] = {}
        if case.kind == "linear_static":
            row = {v.pattern_id: v.factor for v in case.patterns}
        elif case.kind == "linear_add":
            for term in case.cases:
                for pattern, factor in result[term.case_id].items():
                    row[pattern] = row.get(pattern, 0.0) + term.factor * factor
        else:
            raise BackendError("UNSUPPORTED_FEATURE", "Postprocessor requires signed static cases")
        result[case.id] = row
    return result


def member_views(
    raw: RawResult,
    model: AnalysisModel,
    *,
    factors_override: dict[str, dict[str, float]] | None = None,
) -> tuple[MemberView, ...]:
    members = (
        raw.native_data.members
        if raw.native_data is not None
        else (
            raw.spatial_data.submembers
            if raw.spatial_data is not None
            else raw.plane_data.result.members
            if raw.plane_data is not None
            else ()
        )
    )
    return member_views_from_members(
        members,
        model,
        factors_override=factors_override,
        raw_sign_convention=(
            raw.spatial_data.section_sign_convention
            if raw.spatial_data is not None
            else "pynite-3.2.0-public"
        ),
    )


def member_views_from_members(
    members: tuple[NativeMemberResult | SpatialSubmember, ...],
    model: AnalysisModel,
    *,
    factors_override: dict[str, dict[str, float]] | None = None,
    raw_sign_convention: str = "pynite-3.2.0-public",
) -> tuple[MemberView, ...]:
    elements = {e.source_id: e for e in model.elements}
    nodes = {n.source_id: n for n in model.nodes}
    materials = {m.id: m for m in model.materials}
    factors = pattern_factors(model) if factors_override is None else factors_override
    result = []
    for member in members:
        element = elements.get(member.entity_id)
        if element is None or member.analysis_id != element.analysis_id:
            raise BackendError("RESULT_MAPPING_INVALID", "Unknown member/source mapping")
        section = element.section
        if not isinstance(
            section, (Frame2DSection, Frame3DSection, Truss2DSection)
        ) or element.kind not in {"frame2d", "frame3d", "truss2d"}:
            raise BackendError("UNSUPPORTED_FEATURE", "Unverified result formulation")
        material = materials[section.material_id]
        modifiers = element.stiffness_modifiers
        if modifiers is not None and not isinstance(modifiers, FrameStiffnessModifiers):
            raise BackendError(
                "RESULT_MAPPING_INVALID", "Frame effective stiffness metadata differs"
            )
        axial = modifiers.axial if modifiers else 1.0
        bend_y = modifiers.bending_y if modifiers else 1.0
        bend_z = modifiers.bending_z if modifiers else 1.0
        torsion = modifiers.torsion if modifiers else 1.0
        shear_y = modifiers.shear_y if modifiers else 1.0
        shear_z = modifiers.shear_z if modifiers else 1.0
        GAy = GAz = None
        if element.formulation == "timoshenko":
            if (
                not isinstance(section, Frame3DSection)
                or section.Ay is None
                or section.Az is None
                or material.nu is None
            ):
                raise BackendError("RESULT_MAPPING_INVALID", "Missing frozen Timoshenko parameters")
            G = material.G or material.E / (2 * (1 + material.nu))
            GAy, GAz = G * section.Ay * shear_y, G * section.Az * shear_z
        if isinstance(member, SpatialSubmember):
            length = member.station_end - member.station_start
            start, child_id = member.station_start, member.engine_submember_id
        else:
            length, start, child_id = member.length, 0.0, member.analysis_id
        node_i, node_j = (nodes[n] for n in member.node_ids)
        axes = np.asarray(element.local_axes)
        if not np.allclose(member.local_axes, axes, rtol=0, atol=2e-12) or not np.allclose(
            np.asarray(node_j.coordinates) - node_i.coordinates,
            axes[0] * length,
            rtol=1e-10,
            atol=1e-12,
        ):
            raise BackendError("RESULT_MAPPING_INVALID", "Member axes/geometry differ")
        parent_origin = np.asarray(model.nodes[element.node_indices[0]].coordinates)
        if not np.isclose(
            float((np.asarray(node_i.coordinates) - parent_origin) @ axes[0]),
            start,
            rtol=1e-10,
            atol=1e-12,
        ):
            raise BackendError(
                "RESULT_MAPPING_INVALID", "Child station differs from source geometry"
            )
        for case in member.cases:
            q = np.zeros(3, dtype=np.float64)
            for load in model.loads:
                if load.kind == "uniform_frame" and load.target_analysis_id == element.analysis_id:
                    q += np.asarray(load.values) * factors[case.case_id].get(load.pattern_id, 0.0)
            d, actions = np.zeros(12), np.zeros(12)
            if isinstance(case, SpatialMemberCase):
                d[:] = case.local_joint_displacements
                actions[:] = case.end_actions
                native_signs = raw_sign_convention == "native-positive-x-cut/1"
                observations = tuple(
                    Observation(
                        s.station - start,
                        s.local_force if native_signs else tuple(-v for v in s.local_force),
                        s.local_moment
                        if native_signs
                        else (-s.local_moment[0], s.local_moment[1], -s.local_moment[2]),
                        s.local_translation,
                    )
                    for s in case.samples
                )
            else:
                slots = [0, 1, 5, 6, 7, 11] if element.kind == "frame2d" else [0, 1, 6, 7]
                d[slots], actions[slots] = case.local_displacements, case.end_actions
                observations = tuple(
                    Observation(
                        s.x,
                        (
                            s.axial_force,
                            -s.shear_force if element.kind == "frame2d" else None,
                            None,
                        ),
                        (None, None, s.bending_moment if element.kind == "frame2d" else None),
                        (s.axial_displacement, s.transverse_displacement, None),
                    )
                    for s in case.samples
                )
            result.append(
                MemberView(
                    entity_id=member.entity_id,
                    analysis_id=member.analysis_id,
                    child_id=child_id,
                    case_id=case.case_id,
                    kind=section.kind,
                    start=start,
                    length=length,
                    origin=node_i.coordinates,
                    axes=element.local_axes,
                    node_ids=member.node_ids,
                    d=d,
                    actions=actions,
                    q=q,
                    area=section.A,
                    EA=material.E * section.A * axial,
                    EIy=material.E * section.Iy * bend_y
                    if isinstance(section, Frame3DSection)
                    else 0.0,
                    EIz=material.E * section.Iz * bend_z
                    if isinstance(section, (Frame2DSection, Frame3DSection))
                    else 0.0,
                    GJ=(material.G or material.E / (2 * (1 + material.nu))) * section.J * torsion
                    if isinstance(section, Frame3DSection) and material.nu is not None
                    else 0.0,
                    release_i=member.releases_i,
                    release_j=member.releases_j,
                    observations=observations,
                    GAy=GAy,
                    GAz=GAz,
                )
            )
            if any(not 0 <= s.x <= length for s in observations):
                raise BackendError("RESULT_MAPPING_INVALID", "Sample outside source child")
    for case_id in {m.case_id for m in result}:
        for source, element in elements.items():
            if element.kind not in {"frame2d", "frame3d", "truss2d"}:
                continue
            ranges = sorted(
                (m.start, m.start + m.length)
                for m in result
                if m.case_id == case_id and m.entity_id == source
            )
            if (
                not ranges
                or not np.isclose(ranges[0][0], 0, atol=1e-12)
                or not np.isclose(ranges[-1][1], element.measure, rtol=1e-10, atol=1e-12)
                or any(
                    not np.isclose(a[1], b[0], rtol=1e-10, atol=1e-12)
                    for a, b in zip(ranges, ranges[1:], strict=False)
                )
            ):
                raise BackendError(
                    "RESULT_MAPPING_INVALID", "Missing/overlapping physical child ranges"
                )
    return tuple(result)
