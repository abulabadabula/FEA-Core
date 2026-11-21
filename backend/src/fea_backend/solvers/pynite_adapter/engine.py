"""Pinned public Pynite API boundary. Every call owns its mutable FEModel3D."""

import contextlib
import io
import math
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.sparse import diags
from scipy.sparse.linalg import LinearOperator, onenormest, splu

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.models import Frame3DSection
from fea_backend.domain.spatial_results import (
    SpatialCaseResult,
    SpatialMemberCase,
    SpatialSample,
    SpatialSubmember,
)
from fea_backend.errors import BackendError

DOFS = ("UX", "UY", "UZ", "RX", "RY", "RZ")
DIRECTIONS = ("FX", "FY", "FZ", "MX", "MY", "MZ")
Array = NDArray[np.float64]


def case_factors(model: AnalysisModel) -> dict[str, dict[str, float]]:
    """Expand the compiler's topologically ordered linear DAG, exactly once."""
    expanded: dict[str, dict[str, float]] = {}
    work = 0
    for case in model.cases:
        factors: dict[str, float] = {}
        if case.kind == "linear_static":
            for item in case.patterns:
                factors[item.pattern_id] = factors.get(item.pattern_id, 0.0) + item.factor
        elif case.kind == "linear_add":
            for coefficient in case.cases:
                if coefficient.case_id not in expanded:
                    raise BackendError("UNSUPPORTED_FEATURE", "Nonlinear or invalid case DAG")
                for pattern, value in expanded[coefficient.case_id].items():
                    work += 1
                    if work > 100_000:
                        raise BackendError("PYNITE_RESOURCE_LIMIT", "Case expansion limit exceeded")
                    factors[pattern] = factors.get(pattern, 0.0) + coefficient.factor * value
        else:
            raise BackendError("UNSUPPORTED_FEATURE", "Only static linear cases supported")
        if not all(math.isfinite(v) for v in factors.values()):
            raise BackendError("NONFINITE_RESULT", "Case factors exceed finite range")
        expanded[case.id] = factors
    return expanded


def internal_nodes(model: AnalysisModel) -> tuple[str, ...]:
    found = []
    for element in model.elements:
        a, b = (model.nodes[i] for i in element.node_indices)
        origin = np.asarray(a.coordinates, dtype=np.float64)
        direction = np.asarray(element.local_axes[0], dtype=np.float64)
        for node in model.nodes:
            if node in (a, b):
                continue
            offset = np.asarray(node.coordinates, dtype=np.float64) - origin
            t = float(offset @ direction)
            # Same collinearity threshold as pinned PhysMember.descritize (not a patch).
            if 0 < t < element.measure and np.linalg.norm(offset - t * direction) <= (
                1e-12 * (1 + element.measure)
            ):
                found.append(element.source_id)
                break
    return tuple(found)


def _build(model: AnalysisModel, cases: tuple[str, ...]) -> Any:
    from Pynite import FEModel3D

    engine: Any = FEModel3D()
    for node in model.nodes:
        engine.add_node(node.analysis_id, *node.coordinates)
    for material in model.materials:
        assert material.nu is not None
        shear = material.G if material.G is not None else material.E / (2 * (1 + material.nu))
        # rho is required upstream, but not used: compiled self-weight is already explicit.
        engine.add_material(material.id, material.E, shear, material.nu, 0.0)
    for element in model.elements:
        section = element.section
        assert isinstance(section, Frame3DSection)
        if section.id not in engine.sections:
            engine.add_section(section.id, section.A, section.Iy, section.Iz, section.J)
        a, b = (model.nodes[i].analysis_id for i in element.node_indices)
        args = (element.analysis_id, a, b, section.material_id, section.id)
        engine.add_member(*args)
        default_axes = np.asarray(engine.members[element.analysis_id].T()[:3, :3])
        target = np.asarray(element.local_axes)
        rotation = math.degrees(
            math.atan2(float(target[1] @ default_axes[2]), float(target[1] @ default_axes[1]))
        )
        # Re-create through public APIs; do not mutate vendor internals or patch its axes.
        engine.delete_member(element.analysis_id)
        engine.add_member(*args, rotation=rotation)
        actual = engine.members[element.analysis_id].T()[:3, :3]
        if not np.allclose(actual, target, rtol=0, atol=2e-12):
            raise BackendError("AXIS_MAPPING_FAILED", "Engine member axes differ from compilation")
        releases = [d in element.releases_i for d in DOFS]
        releases += [d in element.releases_j for d in DOFS]
        engine.def_releases(element.analysis_id, *releases)
    for node in model.nodes:
        fixed = [model.dof_map.entries[i].prescribed_value is not None for i in node.dof_indices]
        engine.def_support(node.analysis_id, *fixed)
    for load in model.loads:
        if load.kind == "nodal":
            for index, value in load.nodal_values:
                entry = model.dof_map.entries[index]
                engine.add_node_load(
                    entry.analysis_node_id,
                    DIRECTIONS[DOFS.index(entry.dof)],
                    value,
                    case=load.pattern_id,
                )
        else:
            for direction, value in zip(("Fx", "Fy", "Fz"), load.values, strict=True):
                if value:
                    engine.add_member_dist_load(
                        load.target_analysis_id, direction, value, value, case=load.pattern_id
                    )
    factors = case_factors(model)
    for case_id in cases:
        if case_id not in factors:
            raise BackendError("INPUT_INVALID", "Requested case absent")
        engine.add_load_combo(case_id, factors[case_id])
    return engine


def _condition_guard(stiffness: Any, free: tuple[int, ...], limit: float) -> None:
    if not free:
        return
    block = stiffness[list(free)][:, list(free)].tocsc()
    diagonal = block.diagonal()
    if not np.isfinite(diagonal).all() or np.any(diagonal <= 0):
        raise BackendError("NUMERICAL_INSTABILITY", "Nonpositive free stiffness")
    scale = diags(1 / np.sqrt(diagonal))
    scaled = (scale @ block @ scale).tocsc()
    try:
        lu = splu(scaled)
        inverse = LinearOperator(
            scaled.shape, matvec=lu.solve, rmatvec=lambda x: lu.solve(x, trans="T")
        )
        estimate = float(onenormest(scaled) * onenormest(inverse))
    except (RuntimeError, ValueError) as exc:
        raise BackendError("NUMERICAL_INSTABILITY", "Singular spatial stiffness") from exc
    if not math.isfinite(estimate) or estimate > limit:
        raise BackendError("NUMERICAL_INSTABILITY", "Spatial stiffness exceeds condition limit")


@dataclass(frozen=True)
class SpatialSolution:
    stiffness: Any  # CSR float64, before constraints, in compiled DOF order
    cases: tuple[SpatialCaseResult, ...]
    submembers: tuple[SpatialSubmember, ...]


def _extract(
    engine: Any,
    model: AnalysisModel,
    cases: tuple[str, ...],
    stations: int,
    sample_members: bool,
    residual_tolerance: float,
    condition_limit: float,
) -> SpatialSolution:
    order = [
        engine.nodes[e.analysis_node_id].ID * 6 + DOFS.index(e.dof) for e in model.dof_map.entries
    ]
    stiffness = engine.Ke(cases[0], check_stability=True, sparse=True).tocsr()
    stiffness = stiffness[order][:, order].astype(np.float64)
    stiffness.sum_duplicates()
    stiffness.sort_indices()
    if not np.isfinite(stiffness.data).all():
        raise BackendError("NONFINITE_RESULT", "Non-finite spatial stiffness")
    _condition_guard(stiffness, model.dof_map.free_indices, condition_limit)
    outputs = []
    for case in cases:
        u = np.asarray(engine.D(case), dtype=np.float64).reshape(-1)[order]
        f = np.asarray(engine.P(case) - engine.FER(case), dtype=np.float64).reshape(-1)[order]
        r = np.asarray(stiffness @ u - f, dtype=np.float64)
        if not all(np.isfinite(v).all() for v in (u, f, r)):
            raise BackendError("NONFINITE_RESULT", "Non-finite spatial result")
        free = list(model.dof_map.free_indices)
        relative = float(np.max(np.abs(r[free]), initial=0)) / max(
            float(np.max(np.abs(f), initial=0)),
            float(np.max(np.abs(stiffness @ u), initial=0)),
            1.0,
        )
        if relative > residual_tolerance:
            raise BackendError("NUMERICAL_RESIDUAL", "Free spatial residual exceeds tolerance")
        outputs.append(
            SpatialCaseResult(
                case_id=case,
                displacements=tuple(u),
                applied_loads=tuple(f),
                reactions=tuple(r),
                free_residual_relative=relative,
            )
        )
    source_nodes = {n.analysis_id: n.source_id for n in model.nodes}
    children = []
    for element in model.elements:
        parent = engine.members[element.analysis_id]
        start = 0.0
        origin = np.asarray(model.nodes[element.node_indices[0]].coordinates)
        axes = np.asarray(element.local_axes)
        for number, child in enumerate(parent.sub_members.values()):
            length = float(child.L())
            if not np.allclose(child.T()[:3, :3], axes, rtol=0, atol=2e-12):
                raise BackendError("AXIS_MAPPING_FAILED", "Child member axes changed")
            results = []
            for case in cases:
                joint = np.asarray(child.d(case), dtype=np.float64).reshape(-1)
                actions = np.asarray(child.f(case), dtype=np.float64).reshape(-1)
                if not np.isfinite(joint).all() or not np.isfinite(actions).all():
                    raise BackendError("NONFINITE_RESULT", "Non-finite member result")
                samples = []
                for position in np.linspace(0.0, length, stations) if sample_members else ():
                    x = float(position)
                    samples.append(
                        SpatialSample(
                            station=start + x,
                            coordinates=tuple(origin + (start + x) * axes[0]),
                            local_translation=tuple(
                                float(child.deflection(d, x, case)) for d in ("dx", "dy", "dz")
                            ),
                            local_force=(
                                float(child.axial(x, case)),
                                float(child.shear("Fy", x, case)),
                                float(child.shear("Fz", x, case)),
                            ),
                            local_moment=(
                                float(child.torque(x, case)),
                                float(child.moment("My", x, case)),
                                float(child.moment("Mz", x, case)),
                            ),
                        )
                    )
                results.append(
                    SpatialMemberCase(
                        case_id=case,
                        local_joint_displacements=tuple(joint),
                        end_actions=tuple(actions),
                        samples=tuple(samples),
                    )
                )
            children.append(
                SpatialSubmember(
                    entity_id=element.source_id,
                    analysis_id=element.analysis_id,
                    engine_member_id=parent.name,
                    engine_submember_id=child.name,
                    node_ids=(source_nodes[child.i_node.name], source_nodes[child.j_node.name]),
                    station_start=start,
                    station_end=start + length,
                    local_axes=element.local_axes,
                    releases_i=element.releases_i if number == 0 else (),
                    releases_j=element.releases_j if number == len(parent.sub_members) - 1 else (),
                    cases=tuple(results),
                )
            )
            start += length
        if not math.isclose(start, element.measure, rel_tol=1e-12):
            raise BackendError("MEMBER_MAPPING_FAILED", "Child lengths differ from source member")
    return SpatialSolution(stiffness, tuple(outputs), tuple(children))


def solve(
    model: AnalysisModel,
    cases: tuple[str, ...],
    *,
    stations: int = 11,
    sample_members: bool = True,
    residual_tolerance: float = 1e-8,
    condition_limit: float = 1e12,
) -> SpatialSolution:
    if not cases or len(set(cases)) != len(cases):
        raise BackendError("INPUT_INVALID", "Missing or duplicate spatial cases")
    try:
        # Upstream may print node IDs on instability even with log=False; suppress at boundary.
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            engine = _build(model, cases)
            engine.analyze_linear(log=False, check_stability=True, sparse=True)
            if set(engine.load_combos) != set(cases):
                raise BackendError("CASE_MAPPING_FAILED", "Engine added unrequested combinations")
            return _extract(
                engine, model, cases, stations, sample_members, residual_tolerance, condition_limit
            )
    except BackendError:
        raise
    except Exception as exc:
        text = str(exc).lower()
        code = (
            "NUMERICAL_INSTABILITY"
            if "singular" in text or "unstable" in text
            else ("ENGINE_EXECUTION_FAILED")
        )
        raise BackendError(code, "Pynite spatial analysis failed") from exc
