"""Stateless spatial EB assembly, one scaled sparse LU for all signed RHSs.

No Pynite imports, global model caches, penalties, dropped equations or database I/O.
Local releases condense BOTH K and f and recover internal end rotations afterwards.
"""

from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.sparse import coo_matrix

from fea_backend.domain.compilation import CompiledElement
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.models import Frame3DSection
from fea_backend.domain.spatial_results import (
    SpatialCaseResult,
    SpatialMemberCase,
    SpatialSample,
    SpatialSubmember,
)
from fea_backend.errors import BackendError
from fea_backend.solvers.native.elements import Array, Condensation
from fea_backend.solvers.native.frame3d.elements import (
    condense,
    sample,
    stiffness,
    transformation,
    uniform_load,
)
from fea_backend.solvers.native.kernel import _case_factors, solve_reduced

DOFS = ("UX", "UY", "UZ", "RX", "RY", "RZ")


@dataclass(frozen=True)
class Segment:
    parent: CompiledElement
    number: int
    node_indices: tuple[int, int]
    start: float
    end: float
    releases_i: tuple[str, ...]
    releases_j: tuple[str, ...]


def segments(model: AnalysisModel, split: bool) -> tuple[Segment, ...]:
    if len(model.nodes) * len(model.elements) > 1_000_000:
        raise BackendError("NATIVE3D_RESOURCE_LIMIT", "Spatial topology check budget exceeded")
    result = []
    for element in model.elements:
        i, j = element.node_indices
        origin = np.asarray(model.nodes[i].coordinates)
        axis = np.asarray(element.local_axes[0])
        chain = [(0.0, i), (element.measure, j)]
        tol = 1e-12 * (1 + element.measure)
        for index, node in enumerate(model.nodes):
            if index in (i, j):
                continue
            if (
                element.rigid_ends is not None
                and node.source_id in element.rigid_ends.physical_node_ids
            ):
                continue
            delta = np.asarray(node.coordinates) - origin
            x = float(delta @ axis)
            if 0 < x < element.measure and np.linalg.norm(delta - x * axis) <= tol:
                if not split:
                    raise BackendError(
                        "PHYSICAL_MEMBER_SPLIT_REQUIRES_OPT_IN",
                        "Interior nodes require the frozen split_at_existing_nodes option",
                    )
                chain.append((x, index))
        chain.sort()
        for number, (a, b) in enumerate(zip(chain, chain[1:], strict=False)):
            if b[0] - a[0] <= tol:
                raise BackendError("INPUT_INVALID", "Coincident split nodes cannot be auto merged")
            result.append(
                Segment(
                    element,
                    number,
                    (a[1], b[1]),
                    a[0],
                    b[0],
                    element.releases_i if number == 0 else (),
                    element.releases_j if number == len(chain) - 2 else (),
                )
            )
        if len(result) > 10_000:
            raise BackendError("NATIVE3D_RESOURCE_LIMIT", "Spatial child element limit exceeded")
    return tuple(result)


def validate_model(model: AnalysisModel) -> None:
    if any(e.stiffness_modifiers is not None for e in model.elements):
        raise BackendError("UNSUPPORTED_FEATURE", "Use native-connected-3d for effective stiffness")
    if model.spatial_reduction is not None or any(e.rigid_ends is not None for e in model.elements):
        raise BackendError("UNSUPPORTED_FEATURE", "Use native-connected-3d for spatial connections")
    if any(
        v is not None
        for v in (model.equal_reduction, model.diaphragm_reduction, model.body_reduction)
    ):
        raise BackendError("UNSUPPORTED_FEATURE", "Spatial MPC is not verified for native-3d")
    if (
        not model.elements
        or not model.nodes
        or len(model.dof_map.entries) > 6000
        or len(model.cases) > 32
    ):
        raise BackendError("NATIVE3D_RESOURCE_LIMIT", "Spatial DOF/case limit exceeded")
    for element in model.elements:
        if (
            element.kind != "frame3d"
            or element.formulation != "euler_bernoulli"
            or not isinstance(element.section, Frame3DSection)
            or set(element.releases_i + element.releases_j) - {"RX", "RY", "RZ"}
        ):
            raise BackendError(
                "UNSUPPORTED_FEATURE", "Only spatial EB frames/rotational releases verified"
            )
    if any(len(n.dof_indices) != 6 for n in model.nodes):
        raise BackendError(
            "UNSUPPORTED_FEATURE", "Every spatial node requires six active frame DOFs"
        )
    if any(m.nu is None for m in model.materials):
        raise BackendError("MATERIAL_INVALID", "Spatial isotropic material requires nu and G")
    if any(load.kind not in {"nodal", "uniform_frame"} for load in model.loads):
        raise BackendError("UNSUPPORTED_FEATURE", "Unverified spatial load")
    if any(c.kind not in {"linear_static", "linear_add"} for c in model.cases):
        raise BackendError("UNSUPPORTED_FEATURE", "Only signed linear static cases verified")


@dataclass(frozen=True)
class SpatialSolution:
    stiffness: Any  # CSR float64, in original compiled DOF order
    cases: tuple[SpatialCaseResult, ...]
    submembers: tuple[SpatialSubmember, ...]
    condition_estimate: float
    factorizations: int


@dataclass(frozen=True)
class MemberAssembly:
    segment: Segment
    indices: tuple[int, ...]
    transform: Array
    condensation: Condensation
    q: Array
    load: Array
    rigidities: tuple[float, float, float]
    shear_rigidities: tuple[float, float] | None = None


def solve(
    model: AnalysisModel,
    case_ids: tuple[str, ...] | None = None,
    *,
    stations: int = 11,
    sample_members: bool = True,
    split_at_existing_nodes: bool = False,
    condition_limit: float = 1e12,
    residual_tolerance: float = 1e-8,
) -> SpatialSolution:
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            return _solve(
                model,
                case_ids,
                stations,
                sample_members,
                split_at_existing_nodes,
                condition_limit,
                residual_tolerance,
            )
    except (FloatingPointError, OverflowError) as exc:
        raise BackendError("NONFINITE_RESULT", "Spatial arithmetic exceeds finite range") from exc


def _solve(
    model: AnalysisModel,
    case_ids: tuple[str, ...] | None,
    stations: int,
    sample_members: bool,
    split: bool,
    condition_limit: float,
    residual_tolerance: float,
) -> SpatialSolution:
    validate_model(model)
    if (
        type(stations) is not int
        or not 2 <= stations <= 101
        or not 1e4 <= condition_limit <= 1e12
        or not 1e-14 <= residual_tolerance <= 1e-8
    ):
        raise BackendError("INPUT_INVALID", "Invalid native spatial numerical settings")
    children = segments(model, split)
    cases, factors = _case_factors(model, case_ids)
    if sample_members and len(children) * len(cases) * stations > 100_000:
        raise BackendError("NATIVE3D_RESOURCE_LIMIT", "Spatial member sample limit exceeded")
    patterns = {p.id: i for i, p in enumerate(model.patterns)}
    materials = {m.id: m for m in model.materials}
    n, m = len(model.dof_map.entries), len(cases)
    loads = np.zeros((n, m), dtype=np.float64)
    distributed: dict[str, Array] = {}
    for load in model.loads:
        weights = factors[patterns[load.pattern_id]]
        if load.kind == "nodal":
            for index, value in load.nodal_values:
                loads[index] += value * weights
        else:
            if load.coordinate_system != "local":
                raise BackendError("INPUT_INVALID", "Compiled uniform load must use local axes")
            q = distributed.setdefault(load.target_analysis_id, np.zeros((3, m)))
            q += np.asarray(load.values)[:, None] * weights
    rows, cols, values, members = [], [], [], []
    for child in children:
        element = child.parent
        section = element.section
        assert isinstance(section, Frame3DSection)
        material = materials[section.material_id]
        assert material.nu is not None
        G = material.G if material.G is not None else material.E / (2 * (1 + material.nu))
        L = child.end - child.start
        original = stiffness(L, material.E, G, section.A, section.Iy, section.Iz, section.J)
        released = tuple(DOFS.index(d) for d in child.releases_i) + tuple(
            6 + DOFS.index(d) for d in child.releases_j
        )
        condensation = condense(original, released)
        transform = transformation(np.asarray(element.local_axes))
        indices = tuple(i for node in child.node_indices for i in model.nodes[node].dof_indices)
        q = distributed.get(element.analysis_id, np.zeros((3, m)))
        f = uniform_load(L, q)
        effective = transform.T @ condensation.loads(f)
        loads[list(indices)] += effective
        k = transform.T @ condensation.stiffness @ transform
        # Explicitly symmetrize roundoff only; no alteration of physical null spaces.
        k = (k + k.T) / 2
        rows.extend(np.repeat(indices, 12).tolist())
        cols.extend(np.tile(indices, 12).tolist())
        values.extend(k.ravel().tolist())
        members.append(
            MemberAssembly(
                child,
                indices,
                transform,
                condensation,
                q,
                f,
                (material.E * section.A, material.E * section.Iy, material.E * section.Iz),
            )
        )
    K = coo_matrix((values, (rows, cols)), shape=(n, n), dtype=np.float64).tocsr()
    K.sum_duplicates()
    K.eliminate_zeros()
    K.sort_indices()
    if not np.isfinite(K.data).all() or not np.isfinite(loads).all():
        raise BackendError("NONFINITE_RESULT", "Non-finite spatial assembly")
    free, fixed = list(model.dof_map.free_indices), list(model.dof_map.constrained_indices)
    u = np.zeros_like(loads)
    for index in fixed:
        u[index] = float(model.dof_map.entries[index].prescribed_value or 0)
    condition, count = 1.0, 0
    if free:
        rhs = loads[free] - K[free][:, fixed] @ u[fixed]
        u[free], condition = solve_reduced(K[free][:, free].tocsc(), rhs, condition_limit)
        count = 1
    residual = np.asarray(K @ u - loads)
    if not np.isfinite(u).all() or not np.isfinite(residual).all():
        raise BackendError("NONFINITE_RESULT", "Non-finite spatial displacement/reaction")
    outputs = []
    for column, case_id in enumerate(cases):
        error = float(np.max(np.abs(residual[free, column]), initial=0)) / max(
            float(np.max(np.abs(loads[:, column]), initial=0)),
            float(np.max(np.abs((K @ u)[:, column]), initial=0)),
            1.0,
        )
        if error > residual_tolerance:
            raise BackendError("NUMERICAL_RESIDUAL", "Spatial free residual exceeds tolerance")
        outputs.append(
            SpatialCaseResult(
                case_id=case_id,
                displacements=tuple(u[:, column]),
                applied_loads=tuple(loads[:, column]),
                reactions=tuple(residual[:, column]),
                free_residual_relative=error,
            )
        )
    recovered = []
    for member in members:
        child, e = member.segment, member.segment.parent
        L = child.end - child.start
        joint = member.transform @ u[list(member.indices)]
        internal = member.condensation.recover(joint, member.load)
        actions = member.condensation.original @ internal - member.load
        member_cases = []
        origin = np.asarray(model.nodes[child.node_indices[0]].coordinates)
        for column, case_id in enumerate(cases):
            samples = []
            for x in np.linspace(0.0, L, stations) if sample_members else ():
                displacement, force, moment = sample(
                    L,
                    member.rigidities,
                    internal[:, column],
                    actions[:, column],
                    member.q[:, column],
                    float(x),
                )
                samples.append(
                    SpatialSample(
                        station=child.start + float(x),
                        coordinates=tuple(origin + float(x) * np.asarray(e.local_axes[0])),
                        local_translation=tuple(displacement),
                        local_force=tuple(force),
                        local_moment=tuple(moment),
                    )
                )
            member_cases.append(
                SpatialMemberCase(
                    case_id=case_id,
                    local_joint_displacements=tuple(joint[:, column]),
                    end_actions=tuple(actions[:, column]),
                    samples=tuple(samples),
                )
            )
        recovered.append(
            SpatialSubmember(
                entity_id=e.source_id,
                analysis_id=e.analysis_id,
                engine_member_id=e.analysis_id,
                engine_submember_id=f"{e.analysis_id}:native:{child.number}",
                node_ids=tuple(model.nodes[i].source_id for i in child.node_indices),
                station_start=child.start,
                station_end=child.end,
                local_axes=e.local_axes,
                releases_i=child.releases_i,
                releases_j=child.releases_j,
                cases=tuple(member_cases),
            )
        )
    return SpatialSolution(K, tuple(outputs), tuple(recovered), condition, count)
