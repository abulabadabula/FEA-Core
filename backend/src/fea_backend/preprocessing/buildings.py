"""Explicit floors/monitor pairs and mesh-aligned wall patches; no geometric guessing."""

from typing import Never

from fea_backend.domain.compilation import CompileSettings
from fea_backend.domain.models import CanonicalModel, Dof, Frame3D
from fea_backend.errors import BackendError
from fea_backend.preprocessing.rigid_ends import expand_ends


def validate_building(
    model: CanonicalModel, config: CompileSettings, active: dict[str, tuple[Dof, ...]]
) -> None:
    building = model.building
    if building is None:
        return

    def fail(message: str) -> Never:
        raise BackendError("BUILDING_DEFINITION_INVALID", message)

    if model.dimension != 3 or config.constraint_policy != "spatial_rigid_3d":
        fail("Building summaries require spatial_rigid_3d")
    budget = len(building.stories) * len(model.elements) + sum(
        len(p.element_ids) * 4 for p in building.piers
    )
    if budget > config.topology_check_budget:
        raise BackendError("TOPOLOGY_RESOURCE_LIMIT", "Building cut/patch budget exceeded")
    nodes = {n.id: n.coordinates for n in model.nodes}
    elements = {e.id: e for e in model.elements}
    constraints = {c.id: c for c in model.constraints}
    source_ids = {
        v.id
        for group in (
            model.nodes,
            model.elements,
            model.sections,
            model.materials,
            model.constraints,
            model.load_patterns,
            model.loads,
            model.load_cases,
            model.load_combinations,
            model.groups,
        )
        for v in group
    }
    if source_ids & {
        building.id,
        *(s.id for s in building.stories),
        *(p.id for p in building.piers),
    }:
        fail("Building/story/pier IDs must not collide with source entities")
    tol = config.length_tolerance
    previous = building.base_elevation
    bounds = {}
    _, rigid, _ = expand_ends(model, config.constraint_policy, tol)
    for story in building.stories:
        height = story.elevation - previous
        if height <= 2 * tol:
            fail("Story height must exceed twice the geometry tolerance")
        bounds[story.id] = (previous, story.elevation)
        diaphragm = constraints.get(story.diaphragm_id)
        if (
            diaphragm is None
            or diaphragm.kind != "Diaphragm"
            or diaphragm.diaphragm is None
            or diaphragm.diaphragm.reference_node_id != story.reference_node_id
            or story.reference_node_id not in nodes
            or not {"UX", "UY", "UZ", "RZ"} <= set(active.get(story.reference_node_id, ()))
        ):
            fail(f"{story.id}: reference must be the floor master with UX/UY/UZ/RZ")
        assert diaphragm is not None
        if any(
            n not in nodes or abs(nodes[n][2] - story.elevation) > tol for n in diaphragm.node_ids
        ):
            fail(f"{story.id}: diaphragm nodes must lie on the declared level")
        if len({p.id for p in story.drift_pairs}) != len(story.drift_pairs):
            fail(f"{story.id}: duplicate drift monitor ID")
        for pair in story.drift_pairs:
            top, bottom = nodes.get(pair.top_node_id), nodes.get(pair.bottom_node_id)
            if (
                top is None
                or bottom is None
                or pair.top_node_id not in diaphragm.node_ids
                or not {"UX", "UY"} <= set(active.get(pair.bottom_node_id, ()))
                or abs(top[2] - story.elevation) > tol
                or abs(bottom[2] - previous) > tol
                or max(abs(top[i] - bottom[i]) for i in (0, 1)) > tol
            ):
                fail(f"{story.id}/{pair.id}: require aligned physical nodes on adjacent levels")
        # Every elastic finite element must be wholly on one side of each cut.
        for e in model.elements:
            if any(n not in nodes for n in e.node_ids):
                fail("Unknown element node in building geometry")
            xyz = (
                rigid[e.id].face_coordinates
                if isinstance(e, Frame3D) and e.id in rigid
                else tuple(nodes[n] for n in e.node_ids)
            )
            z = [p[2] for p in xyz]
            if min(z) < previous - tol and max(z) > previous + tol:
                fail(f"{story.id}: cut crosses unsplit elastic element {e.id}")
        previous = story.elevation
    if any(p[2] > previous + tol or p[2] < building.base_elevation - tol for p in nodes.values()):
        fail("Physical nodes must lie between the declared base and roof")
    claimed: set[str] = set()
    for pier in building.piers:
        if pier.story_id not in bounds or len(set(pier.element_ids)) != len(pier.element_ids):
            fail(f"{pier.id}: unknown story or repeated element")
        if claimed & set(pier.element_ids):
            fail(f"{pier.id}: wall elements cannot belong to overlapping piers")
        claimed.update(pier.element_ids)
        low, high = bounds[pier.story_id]
        patches = []
        all_z = []
        for identity in pier.element_ids:
            wall_element = elements.get(identity)
            if (
                wall_element is None
                or wall_element.kind != "surface"
                or wall_element.formulation not in {"Membrane", "Shell-Thin", "Shell-Thick"}
            ):
                fail(f"{pier.id}: select membrane/shell wall elements")
            xyz = tuple(nodes[n] for n in wall_element.node_ids)
            z = [p[2] for p in xyz]
            if min(z) < low - tol or max(z) > high + tol or max(z) - min(z) <= tol:
                fail(f"{pier.id}: wall elements must stay inside their story and be vertical")
            if not any(max(p[i] for p in xyz) - min(p[i] for p in xyz) <= tol for i in (0, 1)):
                fail(f"{pier.id}: wall patch must use Cartesian vertical planes")
            patches.append(set(wall_element.node_ids))
            all_z.extend(z)
        if abs(min(all_z) - low) > tol or abs(max(all_z) - high) > tol:
            fail(f"{pier.id}: patch must reach both story interfaces")
        # Edge adjacency is linear in patch size; shared vertices alone are not a wall patch.
        edge_members: dict[tuple[str, str], list[int]] = {}
        for i, identity in enumerate(pier.element_ids):
            ids = elements[identity].node_ids
            for a, b in zip(ids, ids[1:] + ids[:1], strict=True):
                edge_members.setdefault((min(a, b), max(a, b)), []).append(i)
        neighbours: dict[int, set[int]] = {i: set() for i in range(len(patches))}
        for owners in edge_members.values():
            if len(owners) > 2:
                fail(f"{pier.id}: nonmanifold wall patch")
            for i in owners:
                neighbours[i].update(owners)
        seen, pending = set(), [0]
        while pending:
            i = pending.pop()
            if i not in seen:
                seen.add(i)
                pending.extend(neighbours[i] - seen)
        if len(seen) != len(patches):
            fail(f"{pier.id}: disconnected wall patch")
