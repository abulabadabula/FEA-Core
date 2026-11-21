"""Source spatial equations and sparse exact affine elimination, without stiffness."""

import math

from fea_backend.domain.diaphragm import AffineTerm
from fea_backend.domain.models import CanonicalModel, Dof, Node
from fea_backend.domain.spatial_connections import (
    RigidFrameGeometry,
    SpatialConstraintEquation,
    SpatialReduction,
)
from fea_backend.errors import BackendError

DOFS: tuple[Dof, ...] = ("UX", "UY", "UZ", "RX", "RY", "RZ")


def source_equations(
    model: CanonicalModel,
    entries: tuple[tuple[str, Dof], ...],
    positions: dict[str, tuple[float, float, float]],
    prescribed: dict[tuple[str, Dof], float],
    ends: dict[str, RigidFrameGeometry],
    tolerance: float,
) -> tuple[tuple[SpatialConstraintEquation, ...], int]:
    lookup = {key: i for i, key in enumerate(entries)}
    equations = []

    def require(node: str, dof: Dof) -> int:
        if (node, dof) not in lookup:
            raise BackendError("MPC_INACTIVE_DOF", f"Required physical {dof} is absent at {node}")
        return lookup[node, dof]

    def append(
        cid: str, kind: str, node: str, dof: Dof, terms: dict[int, float], value: float = 0.0
    ) -> None:
        equations.append(
            SpatialConstraintEquation.model_validate(
                dict(
                    constraint_id=cid,
                    kind=kind,
                    node_id=node,
                    dof=dof,
                    value=value,
                    terms=[
                        dict(index=i, coefficient=v) for i, v in sorted(terms.items()) if v != 0
                    ],
                )
            )
        )

    for key in entries:
        if key in prescribed:
            append("support", "support", key[0], key[1], {lookup[key]: 1.0}, prescribed[key])
    support_count = len(equations)

    def rigid(cid: str, kind: str, ref: str, slave: str, dofs: tuple[Dof, ...]) -> None:
        dx, dy, dz = (positions[slave][j] - positions[ref][j] for j in range(3))
        rows = {
            "UX": {"UX": 1.0, "RY": dz, "RZ": -dy},
            "UY": {"UY": 1.0, "RX": -dz, "RZ": dx},
            "UZ": {"UZ": 1.0, "RX": dy, "RY": -dx},
            "RX": {"RX": 1.0},
            "RY": {"RY": 1.0},
            "RZ": {"RZ": 1.0},
        }
        for d in dofs:
            terms = {require(slave, d): 1.0}
            for rd, v in rows[d].items():
                if v:
                    terms[require(ref, rd)] = -v  # type: ignore[arg-type]
            append(cid, kind, slave, d, terms)

    for c in sorted(model.constraints, key=lambda c: c.id):
        if (
            len(c.node_ids) < 2
            or len(set(c.node_ids)) != len(c.node_ids)
            or not c.dofs
            or len(set(c.dofs)) != len(c.dofs)
        ):
            raise BackendError("MPC_INVALID_EQUATION", "Distinct nodes and selected DOFs required")
        if any(n not in positions for n in c.node_ids):
            raise BackendError("MPC_INVALID_EQUATION", "Unknown constraint node")
        if c.kind == "Diaphragm":
            if c.diaphragm is None or set(c.dofs) != {"UX", "UY"}:
                raise BackendError(
                    "DIAPHRAGM_DEFINITION_REQUIRED", "Use explicit XY reference and UX/UY"
                )
            ref = c.diaphragm.reference_node_id
            if ref not in c.node_ids:
                raise BackendError("MPC_INVALID_EQUATION", "Reference must belong to diaphragm")
            for d in ("UX", "UY", "RZ"):
                require(ref, d)
            if any(abs(positions[n][2] - positions[ref][2]) > tolerance for n in c.node_ids):
                raise BackendError(
                    "DIAPHRAGM_NOT_COPLANAR", "Rigid floor requires a common XY elevation"
                )
            for n in sorted(c.node_ids):
                if n != ref:
                    rigid(c.id, c.kind, ref, n, ("UX", "UY"))
        elif c.kind == "Body":
            if c.body is None or c.body.reference_node_id not in c.node_ids:
                raise BackendError(
                    "BODY_REFERENCE_REQUIRED", "Explicit physical Body reference required"
                )
            ref = c.body.reference_node_id
            for d in DOFS:
                require(ref, d)
            for n in sorted(c.node_ids):
                if n != ref:
                    rigid(c.id, c.kind, ref, n, c.dofs)
        else:
            ref = c.node_ids[0]
            for n in c.node_ids[1:]:
                if positions[n] != positions[ref]:
                    raise BackendError(
                        "MPC_EQUAL_GEOMETRY_UNSUPPORTED",
                        "Spatial Equal requires coincident nodes; use Body for offsets",
                    )
                for d in c.dofs:
                    append(c.id, c.kind, n, d, {require(n, d): 1.0, require(ref, d): -1.0})
    for eid, e in sorted(ends.items()):
        for ref, face in zip(e.physical_node_ids, e.face_node_ids, strict=True):
            rigid("rigid-end:" + eid, "rigid_arm", ref, face, DOFS)
    return tuple(equations), support_count


def eliminate(
    entries: tuple[tuple[str, Dof], ...],
    equations: tuple[SpatialConstraintEquation, ...],
    support_count: int,
    length: float,
    budget: int,
) -> SpatialReduction:
    n = len(entries)
    if n > 6000:
        raise BackendError("MPC_RESOURCE_LIMIT", "Spatial original DOF budget exceeded")
    scales = [1 / length if d.startswith("R") else 1.0 for _, d in entries]
    lookup = {key: i for i, key in enumerate(entries)}
    pivots: list[int] = []
    basis: list[dict[int, float]] = []
    values: list[float] = []
    work = 0
    for equation in equations:
        row = {t.index: t.coefficient * scales[t.index] for t in equation.terms}
        norm = max(abs(v) for v in row.values())
        row = {i: v / norm for i, v in row.items()}
        rhs = equation.value / norm
        for p, previous, value in zip(pivots, basis, values, strict=True):
            factor = row.pop(p, 0.0)
            if factor:
                work += len(previous)
                if work > budget:
                    raise BackendError(
                        "MPC_RESOURCE_LIMIT", "Spatial elimination fill/work exceeds budget"
                    )
                rhs -= factor * value
                for j, v in previous.items():
                    if j != p:
                        row[j] = row.get(j, 0.0) - factor * v
        row = {i: v for i, v in row.items() if v != 0}
        if not row or max(abs(v) for v in row.values()) <= 1e-12:
            raise BackendError(
                "MPC_CONFLICT" if abs(rhs) > 1e-10 else "MPC_REDUNDANT_EQUATION",
                "Conflicting or dependent support/MPC equations; none are discarded",
            )
        preferred = lookup[equation.node_id, equation.dof]
        pivot = (
            preferred
            if preferred in row and abs(row[preferred]) >= 1e-8 * max(abs(v) for v in row.values())
            else max(row, key=lambda i: abs(row[i]))
        )
        coefficient = row[pivot]
        row = {i: v / coefficient for i, v in row.items()}
        rhs /= coefficient
        pivots.append(pivot)
        basis.append(row)
        values.append(rhs)
    representatives = tuple(i for i in range(n) if i not in set(pivots))
    expressions = {i: {j: 1 / scales[i]} for j, i in enumerate(representatives)}
    offsets = [0.0] * n
    for p, row, value in reversed(list(zip(pivots, basis, values, strict=True))):
        expression: dict[int, float] = {}
        for j, v in row.items():
            if j == p:
                continue
            value -= v * offsets[j]
            for col, b in expressions[j].items():
                expression[col] = expression.get(col, 0.0) - v * b
        expressions[p] = {col: v for col, v in expression.items() if v != 0}
        offsets[p] = value
        work += len(expression)
        if work > budget or sum(len(v) for v in expressions.values()) > 200000:
            raise BackendError("MPC_RESOURCE_LIMIT", "Spatial affine map fill exceeds budget")
    free_columns = {i: j for j, i in enumerate(representatives)}
    rows = tuple(
        (AffineTerm(column=free_columns[i], coefficient=1.0),)
        if i in free_columns
        else tuple(
            AffineTerm(column=j, coefficient=scales[i] * v)
            for j, v in sorted(expressions[i].items())
            if v != 0
        )
        for i in range(n)
    )
    offsets = [v * s for v, s in zip(offsets, scales, strict=True)]
    if not all(math.isfinite(v) for v in offsets) or any(
        not math.isfinite(t.coefficient) for row in rows for t in row
    ):
        raise BackendError("MPC_NUMERIC_RANGE", "Nonfinite spatial affine map")
    return SpatialReduction(
        rows=rows,
        offsets=tuple(offsets),
        representatives=representatives,
        pivots=tuple(pivots),
        equations=equations,
        support_count=support_count,
        rotation_length_scale=length,
    )


def prepare_spatial(
    model: CanonicalModel,
    active: dict[str, tuple[Dof, ...]],
    prescribed: dict[tuple[str, Dof], float],
    policy: str,
    tolerance: float,
    budget: int,
) -> tuple[
    SpatialReduction,
    tuple[Node, ...],
    dict[str, RigidFrameGeometry],
    dict[str, tuple[str, str]],
    dict[str, tuple[Dof, ...]],
]:
    from fea_backend.preprocessing.rigid_ends import expand_ends

    if model.dimension != 3:
        raise BackendError("UNSUPPORTED_FEATURE", "Spatial policy requires a 3D model")
    extras, ends, origins = expand_ends(model, policy, tolerance)
    active = {**active, **{n.id: DOFS for n in extras}}
    entries = tuple((n, d) for n in sorted(active) for d in active[n])
    if not entries:
        raise BackendError("SPATIAL_DOF_EMPTY", "Spatial reduction requires at least one active DOF")
    positions = {n.id: n.coordinates for n in (*model.nodes, *extras)}
    equations, support_count = source_equations(
        model, entries, positions, prescribed, ends, tolerance
    )
    length = max(
        1.0,
        max(
            (abs(t.coefficient) for e in equations if e.kind != "support" for t in e.terms),
            default=1.0,
        ),
    )
    reduction = eliminate(entries, equations, support_count, length, budget)
    return reduction, extras, ends, origins, active
