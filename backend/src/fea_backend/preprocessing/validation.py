"""Deterministic geometry/physics/kinematics checks, without stiffness assembly."""

import heapq
import itertools
import json
import math
from collections import defaultdict

from fea_backend.domain.compilation import CompileSettings, ValidationReport
from fea_backend.domain.models import (
    CanonicalModel,
    Dof,
    Frame2D,
    Frame3D,
    Issue,
    NodalLoad,
    SpectrumCase,
    StaticCase,
    TimeHistoryCase,
    Truss2D,
)
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.domain.validation import reference_issues
from fea_backend.errors import BackendError
from fea_backend.preprocessing.geometry import (
    frame_axes,
    norm,
    plane_jacobians,
    point_on_segment,
    segment_crossing,
    sub,
)

DOFS: tuple[Dof, ...] = ("UX", "UY", "UZ", "RX", "RY", "RZ")


def settings_hash(settings: CompileSettings) -> str:
    return digest(
        json.dumps(
            settings.model_dump(mode="json"), sort_keys=True, allow_nan=False, separators=(",", ":")
        ).encode()
    )


def active_dofs(
    model: CanonicalModel,
    *,
    shells: bool = False,
    surface_types: bool = False,
    surface_policy: str = "rectangular_surface_cartesian",
) -> dict[str, tuple[Dof, ...]]:
    active: dict[str, set[Dof]] = {n.id: set() for n in model.nodes}
    for element in model.elements:
        dofs: tuple[Dof, ...] = ()
        if isinstance(element, Truss2D):
            dofs = ("UX", "UY")
        elif isinstance(element, Frame2D):
            dofs = ("UX", "UY", "RZ")
        elif isinstance(element, Frame3D):
            dofs = DOFS
        elif (
            shells
            and model.dimension == 3
            and (
                element.formulation == "Shell-Thick"
                or surface_types
                and element.formulation in {"Shell-Thin", "Plate-Thin", "Membrane"}
            )
        ):
            from fea_backend.preprocessing.shell_geometry import shell_dofs

            lookup = {n.id: n.coordinates for n in model.nodes}
            try:
                dofs = shell_dofs(
                    tuple(lookup[n] for n in element.node_ids), element.formulation, surface_policy
                )
            except (BackendError, KeyError):
                dofs = ()  # The geometry validation below emits the blocking issue.
        elif element.formulation in {"plane-stress", "plane-strain"} and model.dimension == 2:
            dofs = ("UX", "UY")
        for node_id in element.node_ids:
            if node_id in active:
                active[node_id].update(dofs)
    return {node: tuple(d for d in DOFS if d in values) for node, values in active.items()}


def case_graph(model: CanonicalModel) -> dict[str, tuple[str, ...]]:
    graph: dict[str, tuple[str, ...]] = {
        case.id: (
            (case.modal_case_id,) if isinstance(case, (SpectrumCase, TimeHistoryCase)) else ()
        )
        for case in model.load_cases
    }
    graph.update({c.id: tuple(v.case_id for v in c.cases) for c in model.load_combinations})
    return graph


def case_order(model: CanonicalModel) -> tuple[str, ...]:
    graph = case_graph(model)
    pending = {key: set(values) for key, values in graph.items()}
    dependents: dict[str, set[str]] = defaultdict(set)
    for key, values in pending.items():
        for value in values:
            dependents[value].add(key)
    ready = [key for key, values in pending.items() if not values]
    heapq.heapify(ready)
    ordered: list[str] = []
    while ready:
        key = heapq.heappop(ready)
        ordered.append(key)
        for child in sorted(dependents[key]):
            pending[child].discard(key)
            if not pending[child]:
                heapq.heappush(ready, child)
    return tuple(ordered)


def matrix_rank(rows: list[list[float]], columns: int) -> int:
    # At most 3/6 rigid-body columns, not a stiffness rank/stability certificate.
    data = [row[:] for row in rows]
    rank = 0
    for column in range(columns):
        if rank == len(data):
            break
        pivot = max(range(rank, len(data)), key=lambda i: abs(data[i][column]))
        if abs(data[pivot][column]) <= 1e-10:
            continue
        data[rank], data[pivot] = data[pivot], data[rank]
        factor = data[rank][column]
        data[rank] = [v / factor for v in data[rank]]
        for i in range(rank + 1, len(data)):
            factor = data[i][column]
            data[i] = [a - factor * b for a, b in zip(data[i], data[rank], strict=True)]
        rank += 1
    return rank


class ModelValidator:
    version = "fea-validator/1"

    def validate(self, model: CanonicalModel) -> tuple[Issue, ...]:
        """M06 DeepValidator port; production uses the same rules as compilation."""
        return self.report(model).issues

    def report(
        self, model: CanonicalModel, settings: CompileSettings | None = None
    ) -> ValidationReport:
        config = settings or CompileSettings()
        issues = list(reference_issues(model))

        def issue(
            code: str,
            pointer: str,
            entities: tuple[str, ...],
            message: str,
            *,
            stage: str = "geometry",
            warning: bool = False,
        ) -> None:
            issues.append(
                Issue.model_validate(
                    dict(
                        code=code,
                        pointer=pointer,
                        entity_ids=entities,
                        message=message,
                        stage=stage,
                        severity="warning" if warning else "error",
                    )
                )
            )

        if config.constraint_policy != "spatial_rigid_3d" and any(
            isinstance(e, Frame3D) and e.end_geometry is not None for e in model.elements
        ):
            issue(
                "UNSUPPORTED_FEATURE",
                "/elements",
                (),
                "Frame end geometry requires spatial_rigid_3d",
                stage="capability",
            )

        if (
            len(model.nodes) > config.max_nodes
            or len(model.elements) > config.max_elements
            or len(model.load_cases) + len(model.load_combinations) > config.max_cases
            or len(model.loads) > config.max_loads
            or len(model.loads)
            + sum(p.self_weight_multiplier != 0 for p in model.load_patterns) * len(model.elements)
            > config.max_loads
        ):
            issue(
                "MODEL_LIMIT_EXCEEDED",
                "",
                (),
                "Model exceeds explicit compiler size limits",
                stage="input",
            )
            return self._report(model, config, issues)
        if any(abs(v) > config.coordinate_limit for n in model.nodes for v in n.coordinates):
            issue("COORDINATE_RANGE", "/nodes", (), "Coordinate exceeds configured numeric range")
            return self._report(model, config, issues)
        valid_reference = 1e-12 <= norm(config.reference_axis) and math.isfinite(
            norm(config.reference_axis)
        )
        if not valid_reference:
            issue(
                "LOCAL_AXIS_REFERENCE_INVALID",
                "/settings/reference_axis",
                (),
                "Finite nonzero reference axis required",
            )
        if not model.elements:
            issue(
                "ELEMENTS_REQUIRED",
                "/elements",
                (),
                "No stiffness-bearing elements declared",
                stage="physical",
            )
        nodes = {n.id: n.coordinates for n in model.nodes}
        sections = {s.id: s for s in model.sections}
        from fea_backend.preprocessing.effective_stiffness import validate_effective

        try:
            validate_effective(model, config.constraint_policy)
        except BackendError as exc:
            issue(exc.code, "/elements", (), exc.message, stage="physical")
        materials = {m.id: m for m in model.materials}
        for i, checked_material in enumerate(model.materials):
            if checked_material.nu is not None and not math.isfinite(
                checked_material.E / (2 * (1 + checked_material.nu))
            ):
                issue(
                    "SHEAR_MODULUS_RANGE",
                    f"/materials/{i}",
                    (checked_material.id,),
                    "Derived shear modulus exceeds finite range",
                    stage="physical",
                )
        active = active_dofs(
            model,
            shells=config.shell_policy != "reject",
            surface_types=config.shell_policy
            in {"rectangular_surface_cartesian", "planar_surface_cartesian"},
            surface_policy=config.shell_policy,
        )
        from fea_backend.preprocessing.buildings import validate_building

        try:
            validate_building(model, config, active)
        except (BackendError, KeyError) as exc:
            issue(
                exc.code if isinstance(exc, BackendError) else "BUILDING_DEFINITION_INVALID",
                "/building",
                (),
                exc.message if isinstance(exc, BackendError) else "Unknown building reference",
                stage="physical",
            )
        cells: dict[tuple[int, ...], list[str]] = defaultdict(list)
        offsets = tuple(itertools.product((-1, 0, 1), repeat=3))
        for i, node in enumerate(model.nodes):
            if not active[node.id]:
                issue(
                    "UNUSED_NODE",
                    f"/nodes/{i}",
                    (node.id,),
                    "No connected supported element activates DOFs",
                    warning=True,
                )
            cell = tuple(math.floor(v / config.length_tolerance) for v in node.coordinates)
            duplicate = False
            for offset in offsets:
                cell_key = tuple(a + b for a, b in zip(cell, offset, strict=True))
                for other in cells.get(cell_key, ()):
                    if norm(sub(node.coordinates, nodes[other])) <= config.length_tolerance:
                        issue(
                            "COINCIDENT_NODES",
                            f"/nodes/{i}",
                            (node.id, other),
                            "Coincident IDs remain distinct; propose explicit merge",
                            warning=True,
                        )
                        duplicate = True
                        break
                if duplicate:
                    break
            cells[cell].append(node.id)
        frames: list[tuple[int, Truss2D | Frame2D | Frame3D]] = []
        connectivity: dict[tuple[str, ...], str] = {}
        for i, element in enumerate(model.elements):
            ptr = f"/elements/{i}"
            if element.kind == "surface" and element.openings:
                issue(
                    "MESH_REQUIRED",
                    ptr + "/openings",
                    (element.id,),
                    "Rectangular openings require a reviewed structured-cartesian/1 mesh",
                )
            if any(n not in nodes for n in element.node_ids):
                continue
            points = tuple(nodes[n] for n in element.node_ids)
            key = tuple(sorted(element.node_ids))
            if key in connectivity:
                issue(
                    "DUPLICATE_ELEMENT",
                    ptr,
                    (element.id, connectivity[key]),
                    "Repeated connectivity may duplicate stiffness",
                    warning=True,
                )
            connectivity[key] = element.id
            section = sections.get(element.section_id)
            material = materials.get(section.material_id) if section is not None else None
            if isinstance(element, (Truss2D, Frame2D, Frame3D)):
                length = norm(sub(points[1], points[0]))
                if length <= config.length_tolerance:
                    issue(
                        "ZERO_LENGTH_ELEMENT",
                        ptr + "/node_ids",
                        (element.id,),
                        "Member length is below tolerance",
                    )
                else:
                    frames.append((i, element))
                if isinstance(element, Frame3D):
                    if length > config.length_tolerance and valid_reference:
                        _, fallback = frame_axes(
                            points[0], points[1], 3, element.rotation, config.reference_axis
                        )
                        if fallback:
                            issue(
                                "LOCAL_AXIS_REFERENCE_FALLBACK",
                                ptr + "/rotation",
                                (element.id,),
                                "Parallel reference replaced by least-aligned global axis",
                                warning=True,
                            )
                    if material is not None and material.nu is None and material.G is None:
                        issue(
                            "SHEAR_MODULUS_REQUIRED",
                            ptr + "/section_id",
                            (element.id, material.id),
                            "3D frame requires G or E/nu",
                            stage="physical",
                        )
                if isinstance(element, (Frame2D, Frame3D)):
                    for end, values in (
                        ("releases_i", element.releases_i),
                        ("releases_j", element.releases_j),
                    ):
                        if len(set(values)) != len(values):
                            issue(
                                "DUPLICATE_DOF",
                                ptr + "/" + end,
                                (element.id,),
                                "Duplicate end release",
                                stage="physical",
                            )
                    if {"UX", "RX"} & set(element.releases_i) & set(element.releases_j):
                        issue(
                            "MEMBER_RELEASE_MECHANISM",
                            ptr + "/releases_i",
                            (element.id,),
                            "Both-end axial/torsional release makes member singular",
                            stage="physical",
                        )
                    elif element.releases_i or element.releases_j:
                        issue(
                            "RELEASE_STABILITY_UNCHECKED",
                            ptr + "/releases_i",
                            (element.id,),
                            "Retain released DOFs; stiffness stability must be checked by solver",
                            stage="physical",
                            warning=True,
                        )
            else:
                if (
                    config.shell_policy != "reject"
                    and model.dimension == 3
                    and (
                        element.formulation == "Shell-Thick"
                        or (
                            config.shell_policy
                            in {"rectangular_surface_cartesian", "planar_surface_cartesian"}
                            and element.formulation in {"Shell-Thin", "Plate-Thin", "Membrane"}
                        )
                    )
                ):
                    from fea_backend.preprocessing.planar_geometry import mapped_jacobians
                    from fea_backend.preprocessing.shell_geometry import (
                        shell_dofs,
                        surface_geometry,
                    )

                    try:
                        _, _, shell_local = surface_geometry(
                            points, element.formulation, config.shell_policy
                        )
                        if (
                            min(
                                norm(sub(points[(j + 1) % len(points)], p))
                                for j, p in enumerate(points)
                            )
                            <= config.length_tolerance
                            or min(mapped_jacobians(shell_local)) <= config.jacobian_tolerance
                        ):
                            raise BackendError(
                                "SHELL_GEOMETRY_INVALID",
                                "Shell violates frozen length/Jacobian tolerances",
                            )
                        shell_dofs(points, element.formulation, config.shell_policy)
                        if material is not None and material.nu is not None and material.nu >= 0.49:
                            raise BackendError(
                                "SHELL_PARAMETERS_UNSUPPORTED", "MITC4 nu>=0.49 is not verified"
                            )
                    except BackendError as exc:
                        issue(
                            exc.code,
                            ptr + "/node_ids",
                            (element.id,),
                            exc.message,
                            stage="capability",
                        )
                elif model.dimension != 2 or element.formulation not in {
                    "plane-stress",
                    "plane-strain",
                }:
                    issue(
                        "UNSUPPORTED_FEATURE",
                        ptr + "/formulation",
                        (element.id,),
                        "Shell/plate/membrane compilation requires a later verified plugin",
                        stage="capability",
                    )
                elif len(points) not in (3, 4):
                    issue(
                        "UNSUPPORTED_FEATURE",
                        ptr + "/node_ids",
                        (element.id,),
                        "Only explicit 3-node/4-node plane elements supported",
                        stage="capability",
                    )
                else:
                    determinants = plane_jacobians(points)
                    if min(determinants) <= config.jacobian_tolerance:
                        issue(
                            "INVALID_ELEMENT_JACOBIAN",
                            ptr + "/node_ids",
                            (element.id,),
                            "Degenerate, clockwise, concave or folded plane element",
                        )
                if material is not None and material.nu is None:
                    issue(
                        "POISSON_RATIO_REQUIRED",
                        ptr + "/section_id",
                        (element.id, material.id),
                        "Plane constitutive law requires Poisson ratio",
                        stage="physical",
                    )
        constrained: dict[tuple[str, Dof], float] = {}
        for i, support in enumerate(model.supports):
            for dof in support.fixed_dofs:
                key_dof = (support.node_id, dof)
                if key_dof in constrained:
                    issue(
                        "DUPLICATE_SUPPORT_DOF",
                        f"/supports/{i}/fixed_dofs",
                        (support.node_id,),
                        "Repeated support DOF",
                        stage="physical",
                    )
                constrained[key_dof] = 0.0
                if dof not in active.get(support.node_id, ()):
                    issue(
                        "INACTIVE_SUPPORT_DOF",
                        f"/supports/{i}/fixed_dofs",
                        (support.node_id,),
                        "Support has no element DOF; no artificial stiffness/index is created",
                        stage="physical",
                        warning=True,
                    )
        prescribed = set()
        for i, prescribed_value in enumerate(config.prescribed_displacements):
            key_dof = (prescribed_value.node_id, prescribed_value.dof)
            if key_dof in prescribed:
                issue(
                    "DUPLICATE_PRESCRIBED_DOF",
                    f"/settings/prescribed_displacements/{i}",
                    (prescribed_value.node_id,),
                    "DOF prescribed more than once",
                    stage="physical",
                )
            prescribed.add(key_dof)
            if key_dof in constrained:
                constrained[key_dof] = prescribed_value.value
            if key_dof not in constrained or prescribed_value.dof not in active.get(
                prescribed_value.node_id, ()
            ):
                issue(
                    "PRESCRIBED_DOF_NOT_SUPPORTED",
                    f"/settings/prescribed_displacements/{i}",
                    (prescribed_value.node_id,),
                    "Prescribed value requires an existing active supported DOF",
                    stage="physical",
                )
        if config.constraint_policy == "spatial_rigid_3d":
            from fea_backend.preprocessing.spatial_connections import prepare_spatial

            if not any(i.stage == "reference" and i.severity == "error" for i in issues):
                try:
                    spatial = prepare_spatial(
                        model,
                        active,
                        constrained,
                        config.constraint_policy,
                        config.length_tolerance,
                        config.topology_check_budget,
                    )
                    if len(model.nodes) + len(spatial[1]) > config.max_nodes:
                        issue(
                            "MODEL_RESOURCE_LIMIT",
                            "/nodes",
                            (),
                            "Generated rigid faces exceed node budget",
                            stage="physical",
                        )
                    if any(
                        abs(v) > config.coordinate_limit for n in spatial[1] for v in n.coordinates
                    ):
                        issue(
                            "COORDINATE_RANGE",
                            "/elements",
                            (),
                            "Rigid face exceeds configured coordinate range",
                            stage="physical",
                        )
                except BackendError as exc:
                    issue(exc.code, "/constraints", (), exc.message, stage="physical")
        elif config.constraint_policy in {"body_rigid_offline", "body_rigid_2d"}:
            from fea_backend.preprocessing.body import compile_body

            if config.constraint_policy == "body_rigid_2d" and model.dimension != 2:
                issue(
                    "UNSUPPORTED_FEATURE",
                    "/constraints",
                    (),
                    "Body production compilation supports 2D only",
                    stage="capability",
                )
            _, body_issues = compile_body(
                model, active, constrained, config.topology_check_budget, config.length_tolerance
            )
            issues.extend(body_issues)
        elif config.constraint_policy in {"diaphragm_xy_2d_offline", "diaphragm_xy_2d"}:
            from fea_backend.preprocessing.diaphragm import compile_diaphragm

            _, diaphragm_issues = compile_diaphragm(
                model, active, constrained, config.topology_check_budget, config.length_tolerance
            )
            issues.extend(diaphragm_issues)
        elif config.constraint_policy in {"equal_2d_offline", "equal_2d"}:
            from fea_backend.preprocessing.equal import compile_equal

            _, equal_issues = compile_equal(
                model, active, constrained, config.topology_check_budget
            )
            issues.extend(equal_issues)
        else:
            for i, constraint in enumerate(model.constraints):
                issue(
                    "UNSUPPORTED_FEATURE",
                    f"/constraints/{i}",
                    (constraint.id,),
                    "MPC requires explicit M22 policy; cannot discard or approximate it",
                    stage="capability",
                )
        for i, load in enumerate(model.loads):
            ptr = f"/loads/{i}"
            if isinstance(load, NodalLoad):
                for dof, value in zip(DOFS, (*load.force, *load.moment), strict=True):
                    if value and dof not in active.get(load.target_id, ()):
                        issue(
                            "LOAD_ON_INACTIVE_DOF",
                            ptr,
                            (load.id, load.target_id),
                            "Nonzero load has no connected stiffness DOF",
                            stage="physical",
                        )
            elif load.kind == "body_force" and load.coordinate_system != "global":
                issue(
                    "UNSUPPORTED_FEATURE",
                    ptr + "/coordinate_system",
                    (load.id,),
                    "Plane body-force density currently requires global XY",
                    stage="capability",
                )
            elif load.kind in {"surface_traction", "normal_pressure"} and (
                config.shell_policy == "reject"
            ):
                issue(
                    "UNSUPPORTED_FEATURE",
                    ptr,
                    (load.id,),
                    "Surface loading requires the verified shell compiler policy",
                    stage="capability",
                )
            if not isinstance(load, NodalLoad) and not math.isfinite(norm(load.value)):
                issue(
                    "LOAD_RANGE_INVALID",
                    ptr + "/value",
                    (load.id,),
                    "Force vector exceeds finite transform range",
                    stage="physical",
                )
            if model.dimension == 2 and not isinstance(load, NodalLoad) and load.value[2] != 0:
                issue(
                    "OUT_OF_PLANE_LOAD",
                    ptr + "/value/2",
                    (load.id,),
                    "Planar element cannot carry out-of-plane force",
                    stage="physical",
                )
        for i, pattern in enumerate(model.load_patterns):
            if pattern.self_weight_multiplier:
                if model.gravity is None or norm(model.gravity) == 0:
                    issue(
                        "GRAVITY_REQUIRED",
                        f"/load_patterns/{i}",
                        (pattern.id,),
                        "Nonzero self weight requires explicit gravity",
                        stage="physical",
                    )
                elif model.dimension == 2 and model.gravity[2] != 0:
                    issue(
                        "OUT_OF_PLANE_GRAVITY",
                        "/gravity/2",
                        (pattern.id,),
                        "Planar gravity must lie in XY",
                        stage="physical",
                    )
                for element in model.elements:
                    section = sections.get(element.section_id)
                    material = materials.get(section.material_id) if section else None
                    if material and (material.mass_density is None or material.mass_density <= 0):
                        issue(
                            "MASS_DENSITY_REQUIRED",
                            f"/load_patterns/{i}",
                            (pattern.id, material.id),
                            "Positive density required for self weight",
                            stage="physical",
                        )
                    if material and material.mass_density and section and model.gravity:
                        area = (
                            section.A
                            if section.kind == "truss2d"
                            or section.kind == "frame2d"
                            or section.kind == "frame3d"
                            else 1.0
                        )
                        weights = [
                            g * material.mass_density * area * pattern.self_weight_multiplier
                            for g in model.gravity
                        ]
                        if not all(math.isfinite(v) for v in weights) or not math.isfinite(
                            math.hypot(*weights)
                        ):
                            issue(
                                "LOAD_RANGE_INVALID",
                                f"/load_patterns/{i}",
                                (pattern.id, element.id),
                                "Generated self-weight exceeds finite range",
                                stage="physical",
                            )
        for i, case in enumerate(model.load_cases):
            if not isinstance(case, StaticCase):
                issue(
                    "UNSUPPORTED_FEATURE",
                    f"/load_cases/{i}",
                    (case.id,),
                    "Dynamic case requires later mass/dynamics compiler",
                    stage="capability",
                )
        if model.mass_sources or model.functions:
            issue(
                "UNSUPPORTED_FEATURE",
                "/mass_sources" if model.mass_sources else "/functions",
                (),
                "Mass/dynamic inputs require later verified compiler",
                stage="capability",
            )
        explicit_modal = False
        if model.metadata.get("modal_analysis") is not None:
            from fea_backend.domain.modal import ModalInput

            try:
                modal = ModalInput.model_validate(model.metadata["modal_analysis"])
                explicit_modal = all(
                    m.node_id in {n.id for n in model.nodes} for m in modal.mass.nodal
                ) and all(
                    p.pattern_id in {p.id for p in model.load_patterns}
                    for p in modal.mass.load_patterns
                )
            except (ValueError, TypeError):
                pass
        if not model.load_cases and not explicit_modal:
            issue(
                "ANALYSIS_CASE_REQUIRED",
                "/load_cases",
                (),
                "Explicit analysis case required",
                stage="physical",
            )
        ordered = set(case_order(model))
        graph = case_graph(model)
        references_valid = not any(i.stage == "reference" and i.severity == "error" for i in issues)
        for collection in ("load_cases", "load_combinations"):
            for i, case in enumerate(getattr(model, collection)):
                if (
                    references_valid
                    and case.id not in ordered
                    and all(v in graph for v in graph[case.id])
                ):
                    issue(
                        "CASE_DEPENDENCY_CYCLE",
                        f"/{collection}/{i}",
                        (case.id,),
                        "Case dependency cycle or dependence on a cycle",
                        stage="reference",
                    )
        if not any(i.stage == "reference" and i.severity == "error" for i in issues):
            if model.constraints and config.constraint_policy in {
                "body_rigid_offline",
                "body_rigid_2d",
                "equal_2d_offline",
                "equal_2d",
                "diaphragm_xy_2d_offline",
                "diaphragm_xy_2d",
                "spatial_rigid_3d",
            }:
                issues.append(
                    Issue(
                        code="MPC_STABILITY_REQUIRES_SOLVE",
                        pointer="/constraints",
                        message=(
                            "MPC models require stiffness/rank checks on the transformed system"
                        ),
                        stage="physical",
                        severity="info",
                    )
                )
            else:
                issues.extend(
                    self._rigid_modes(
                        model,
                        active,
                        constrained,
                        project_active=config.shell_policy
                        in {"rectangular_surface_cartesian", "planar_surface_cartesian"},
                    )
                )
        checked = 0
        for (i, first), (_j, second) in itertools.combinations(frames, 2):
            checked += 1
            if checked > config.topology_check_budget:
                issue(
                    "TOPOLOGY_CHECK_LIMIT",
                    "/elements",
                    (),
                    "Intersection scan budget exhausted; review remaining topology",
                    warning=True,
                )
                break
            if set(first.node_ids) & set(second.node_ids):
                continue
            if segment_crossing(
                nodes[first.node_ids[0]],
                nodes[first.node_ids[1]],
                nodes[second.node_ids[0]],
                nodes[second.node_ids[1]],
                config.length_tolerance,
            ):
                issue(
                    "UNCONNECTED_MEMBER_INTERSECTION",
                    f"/elements/{i}",
                    (first.id, second.id),
                    "Intersecting members do not share a node; propose explicit split",
                    warning=True,
                )
        checked = 0
        for i, element in frames:
            for node_id, point in nodes.items():
                checked += 1
                if checked > config.topology_check_budget:
                    break
                if node_id not in element.node_ids and point_on_segment(
                    point,
                    nodes[element.node_ids[0]],
                    nodes[element.node_ids[1]],
                    config.length_tolerance,
                ):
                    issue(
                        "NODE_ON_MEMBER_INTERIOR",
                        f"/elements/{i}",
                        (element.id, node_id),
                        "Internal node is not connected; propose explicit split",
                        warning=True,
                    )
            if checked > config.topology_check_budget:
                issue(
                    "TOPOLOGY_CHECK_LIMIT",
                    "/nodes",
                    (),
                    "Interior-node scan budget exhausted; review topology",
                    warning=True,
                )
                break
        issues.append(
            Issue(
                code="STIFFNESS_STABILITY_NOT_CHECKED",
                message="No stiffness rank, conditioning or solver capability certification in M07",
                stage="numerical",
                severity="warning",
            )
        )
        return self._report(model, config, issues)

    @staticmethod
    def _report(
        model: CanonicalModel, config: CompileSettings, issues: list[Issue]
    ) -> ValidationReport:
        ordered = tuple(sorted(issues, key=lambda i: (i.stage, i.pointer, i.code, i.entity_ids)))
        return ValidationReport(
            revision_hash=content_hash(model),
            validator_version=ModelValidator.version,
            settings_hash=settings_hash(config),
            issues=ordered,
            compilation_ready=not any(i.severity == "error" for i in ordered),
        )

    @staticmethod
    def _rigid_modes(
        model: CanonicalModel,
        active: dict[str, tuple[Dof, ...]],
        constrained: dict[tuple[str, Dof], float],
        *,
        project_active: bool = False,
    ) -> list[Issue]:
        nodes = {n.id: n.coordinates for n in model.nodes}
        graph: dict[str, set[str]] = {key: set() for key, values in active.items() if values}
        for element in model.elements:
            ids = [n for n in element.node_ids if n in graph]
            for node in ids:
                graph[node].update(ids)
        issues = []
        visited: set[str] = set()
        for root in sorted(graph):
            if root in visited:
                continue
            component, stack = set(), [root]
            while stack:
                node = stack.pop()
                if node in component:
                    continue
                component.add(node)
                stack.extend(graph[node] - component)
            visited.update(component)
            origin = nodes[root]
            length = max((norm(sub(nodes[n], origin)) for n in component), default=1.0) or 1.0
            rows, all_rows = [], []
            for node, dof in ((n, d) for n in sorted(component) for d in active[n]):
                x, y, z = (v / length for v in sub(nodes[node], origin))
                if model.dimension == 2:
                    row = {"UX": [1.0, 0.0, -y], "UY": [0.0, 1.0, x], "RZ": [0.0, 0.0, 1.0]}[dof]
                else:
                    row = {
                        "UX": [1.0, 0.0, 0.0, 0.0, z, -y],
                        "UY": [0.0, 1.0, 0.0, -z, 0.0, x],
                        "UZ": [0.0, 0.0, 1.0, y, -x, 0.0],
                        "RX": [0.0, 0.0, 0.0, 1.0, 0.0, 0.0],
                        "RY": [0.0, 0.0, 0.0, 0.0, 1.0, 0.0],
                        "RZ": [0.0, 0.0, 0.0, 0.0, 0.0, 1.0],
                    }[dof]
                all_rows.append(row)
                if (node, dof) in constrained:
                    rows.append(row)
            required = 3 if model.dimension == 2 else 6
            visible_rank = matrix_rank(all_rows, required) if project_active else required
            if matrix_rank(rows, required) < visible_rank:
                issues.append(
                    Issue(
                        code="RIGID_BODY_MODE",
                        pointer="/supports",
                        entity_ids=(root,),
                        message="Connected component retains an unconstrained rigid-body mode",
                        stage="physical",
                    )
                )
        return issues
