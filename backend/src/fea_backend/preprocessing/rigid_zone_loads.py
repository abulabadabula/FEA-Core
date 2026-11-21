"""Exact source-line UDL resultants on fully rigid end regions, no load deletion."""

from fea_backend.domain.compilation import CompiledElement, CompiledLoad, CompiledNode
from fea_backend.domain.models import CanonicalModel, Frame3DSection
from fea_backend.preprocessing.geometry import cross, scale, sub


def append_rigid_zone_loads(
    model: CanonicalModel,
    loads: list[CompiledLoad],
    elements: list[CompiledElement],
    nodes: list[CompiledNode],
    indices: dict[tuple[str, str], int],
) -> None:
    lookup = {e.analysis_id: e for e in elements}
    originals = {load.id: load for load in model.loads}
    materials = {material.id: material for material in model.materials}
    patterns = {pattern.id: pattern for pattern in model.load_patterns}
    dofs = ("UX", "UY", "UZ", "RX", "RY", "RZ")
    for load in tuple(loads):
        if load.kind != "uniform_frame":
            continue
        e = lookup[load.target_analysis_id]
        geometry = e.rigid_ends
        if geometry is None:
            continue
        if load.origin == "self_weight":
            assert isinstance(e.section, Frame3DSection)
            density = materials[e.section.material_id].mass_density
            assert density is not None
            assert model.gravity is not None
            q = scale(
                model.gravity,
                density * e.section.A * patterns[load.pattern_id].self_weight_multiplier,
            )
        else:
            original = originals[load.source_id]
            assert original.kind == "uniform_frame"
            # Preserve an explicit global vector exactly. R.T*(R*q) can create
            # tiny nonexistent components on an oblique member's rigid zones.
            components = (
                original.value
                if original.coordinate_system == "global"
                else tuple(
                    sum(e.local_axes[j][i] * original.value[j] for j in range(3)) for i in range(3)
                )
            )
            q = (components[0], components[1], components[2])
        for side, length in enumerate(
            (geometry.definition.rigid_length_i, geometry.definition.rigid_length_j)
        ):
            if length == 0:
                continue
            centre = sub(
                scale(geometry.centroid_coordinates[side], 0.5),
                scale(geometry.face_coordinates[side], -0.5),
            )
            delta = sub(centre, geometry.physical_coordinates[side])
            force = scale((q[0], q[1], q[2]), length)
            moment = cross(delta, force)
            ref = geometry.physical_node_ids[side]
            target = next(n.analysis_id for n in nodes if n.source_id == ref)
            loads.append(
                CompiledLoad(
                    source_id=f"rigidload:{len(loads)}",
                    pattern_id=load.pattern_id,
                    target_analysis_id=target,
                    kind="nodal",
                    origin=load.origin,
                    coordinate_system="global",
                    rigid_zone_parent=load.source_id,
                    nodal_values=tuple(
                        (indices[ref, d], v)
                        for d, v in zip(dofs, (*force, *moment), strict=True)
                        if v != 0
                    ),
                )
            )
