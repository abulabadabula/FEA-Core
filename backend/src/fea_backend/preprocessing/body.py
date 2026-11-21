"""Disjoint linear rigid bodies, full original rotations and independent physical supports."""

import numpy as np
from scipy.linalg import qr

from fea_backend.domain.body import BodyEquation, BodyGroup, BodyNode, BodyReduction, BodyTerm
from fea_backend.domain.diaphragm import AffineTerm
from fea_backend.domain.models import CanonicalModel, Dof, Issue

DOFS: tuple[Dof, ...] = ("UX", "UY", "UZ", "RX", "RY", "RZ")
PLANAR: tuple[Dof, ...] = ("UX", "UY", "RZ")


def rigid_rows(
    delta: tuple[float, float, float], dimension: int, length: float
) -> list[list[float]]:
    x, y, z = delta
    if dimension == 2:
        return [[1, 0, -y / length], [0, 1, x / length], [0, 0, 1 / length]]
    return [
        [1, 0, 0, 0, z / length, -y / length],
        [0, 1, 0, -z / length, 0, x / length],
        [0, 0, 1, y / length, -x / length, 0],
        [0, 0, 0, 1 / length, 0, 0],
        [0, 0, 0, 0, 1 / length, 0],
        [0, 0, 0, 0, 0, 1 / length],
    ]


def compile_body(
    model: CanonicalModel,
    active: dict[str, tuple[Dof, ...]],
    prescribed: dict[tuple[str, Dof], float],
    budget: int,
    tolerance: float,
) -> tuple[BodyReduction | None, tuple[Issue, ...]]:
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            return _compile(model, active, prescribed, budget, tolerance)
    except (FloatingPointError, OverflowError, np.linalg.LinAlgError):
        return None, (
            Issue(
                code="MPC_NUMERIC_RANGE",
                message="Unsafe Body support/offset arithmetic",
                pointer="/constraints",
                stage="physical",
            ),
        )


def _compile(
    model: CanonicalModel,
    active: dict[str, tuple[Dof, ...]],
    prescribed: dict[tuple[str, Dof], float],
    budget: int,
    tolerance: float,
) -> tuple[BodyReduction | None, tuple[Issue, ...]]:
    def reject(
        code: str, message: str, ids: tuple[str, ...] = ()
    ) -> tuple[None, tuple[Issue, ...]]:
        return None, (
            Issue(
                code=code, message=message, entity_ids=ids, pointer="/constraints", stage="physical"
            ),
        )

    if not model.constraints:
        return None, ()
    entries = [(n, d) for n in sorted(active) for d in active[n]]
    if len(entries) > 50000:
        return reject("MPC_RESOURCE_LIMIT", "Body original DOF budget exceeded")
    indices = {v: i for i, v in enumerate(entries)}
    nodes = {n.id: n for n in model.nodes}
    rows: list[dict[int, float]] = [
        {i: 1.0} if v not in prescribed else {} for i, v in enumerate(entries)
    ]
    offsets = [prescribed.get(v, 0.0) for v in entries]
    axes = PLANAR if model.dimension == 2 else DOFS
    width = len(axes)
    equations = []
    groups = []
    occupied: set[str] = set()
    signatures = set()
    used = 0
    allowed = {"frame2d", "truss2d"} if model.dimension == 2 else {"frame3d"}
    if any(e.kind not in allowed for e in model.elements):
        return reject(
            "UNSUPPORTED_FEATURE",
            "Body supports frame groups; plane/shell/solid connections are not verified",
        )
    for c in sorted(model.constraints, key=lambda v: v.id):
        used += 1 + width * len(c.node_ids)
        if used > budget:
            return reject("MPC_RESOURCE_LIMIT", "Body compilation work budget exceeded", (c.id,))
        if c.kind != "Body":
            return reject("UNSUPPORTED_FEATURE", "Body policy cannot mix constraint kinds", (c.id,))
        definition = c.body
        if definition is None:
            return reject(
                "BODY_REFERENCE_REQUIRED", "Explicit rigid Body reference node required", (c.id,)
            )
        if (
            len(c.node_ids) < 2
            or len(set(c.node_ids)) != len(c.node_ids)
            or definition.reference_node_id not in c.node_ids
            or any(n not in nodes for n in c.node_ids)
        ):
            return reject(
                "MPC_INVALID_EQUATION",
                "Distinct existing Body nodes must include reference",
                (c.id,),
            )
        if len(set(c.dofs)) != len(c.dofs):
            return reject("MPC_DUPLICATE_DOF", "Repeated Body DOF", (c.id,))
        if set(c.dofs) != set(axes):
            return reject(
                "UNSUPPORTED_FEATURE", "Body requires all rigid translations and rotations", (c.id,)
            )
        signature = definition.reference_node_id, tuple(sorted(c.node_ids))
        if signature in signatures:
            return reject("MPC_DUPLICATE_EQUATION", "Repeated Body group", (c.id,))
        if occupied & set(c.node_ids):
            return reject(
                "MPC_OVERLAPPING_GROUP", "Overlapping/cyclic Body groups are not enabled", (c.id,)
            )
        signatures.add(signature)
        occupied.update(c.node_ids)
        if any((n, d) not in indices for n in c.node_ids for d in axes):
            return reject(
                "MPC_INACTIVE_DOF",
                "Every Body node requires original active rigid DOFs; no virtual rotations",
                (c.id,),
            )
        reference = nodes[definition.reference_node_id]
        refs = tuple(indices[reference.id, d] for d in axes)
        points = tuple(
            BodyNode(
                node_id=n,
                indices=tuple(indices[n, d] for d in axes),
                delta_xyz=tuple(
                    nodes[n].coordinates[j] - reference.coordinates[j] for j in range(3)
                ),
            )
            for n in sorted(c.node_ids)
        )
        # Coincident frame joints are valid rigid welds. Retain actual offsets, never snap them.
        length = max(1.0, max(abs(v) for p in points for v in p.delta_xyz))
        basis = {
            i: np.asarray(row, dtype=np.float64)
            for p in points
            for i, row in zip(
                p.indices, rigid_rows(p.delta_xyz, model.dimension, length), strict=True
            )
        }
        for p in points:
            if p.node_id == reference.id:
                continue
            for dof, index, row in zip(
                axes, p.indices, rigid_rows(p.delta_xyz, model.dimension, 1.0), strict=True
            ):
                equations.append(
                    BodyEquation(
                        constraint_id=c.id,
                        dof=dof,
                        slave_index=index,
                        reference_terms=tuple(
                            BodyTerm(index=refs[j], coefficient=v)
                            for j, v in enumerate(row)
                            if v != 0
                        ),
                    )
                )
        fixed = tuple(i for i in sorted(basis) if entries[i] in prescribed)
        g0 = np.zeros(width)
        null = np.eye(width)
        free = list(range(width))
        if fixed:
            a = np.stack([basis[i] for i in fixed])
            scales = 1 / np.linalg.norm(a, axis=1)
            a *= scales[:, None]
            b = np.array([prescribed[entries[i]] for i in fixed]) * scales
            singular = np.linalg.svd(a, compute_uv=False)
            rank = int(np.count_nonzero(singular > singular[0] * 1e-12))
            if rank < len(fixed):
                residual = a @ np.linalg.lstsq(a, b, rcond=1e-12)[0] - b
                conflict = np.linalg.norm(residual, np.inf) > 1e-11 * max(
                    float(np.max(np.abs(b))), 1e-300
                )
                return reject(
                    "MPC_PRESCRIBED_CONFLICT" if conflict else "MPC_REDUNDANT_SUPPORT",
                    "Body physical supports conflict or are numerically redundant",
                    (c.id,),
                )
            _, _, order = qr(a, mode="economic", pivoting=True)
            pivots = list(order[: len(fixed)])
            free = [j for j in range(width) if j not in pivots]
            null = np.zeros((width, len(free)))
            null[free, np.arange(len(free))] = 1
            g0[pivots] = np.linalg.solve(a[:, pivots], b)
            null[pivots] = np.linalg.solve(a[:, pivots], -a[:, free])
        scales = np.array([1.0 if d.startswith("U") else length for d in axes])
        for index, basis_row in basis.items():
            coefficients = basis_row @ null * scales[free]
            rows[index] = {
                refs[j]: float(v) for j, v in zip(free, coefficients, strict=True) if v != 0
            }
            offsets[index] = float(basis_row @ g0)
        for j in free:
            rows[refs[j]], offsets[refs[j]] = {refs[j]: 1.0}, 0.0
        groups.append(
            BodyGroup(
                constraint_id=c.id,
                reference_node_id=reference.id,
                reference_coordinates=reference.coordinates,
                reference_indices=refs,
                nodes=points,
                support_indices=fixed,
                length_scale=length,
            )
        )
    for i, entry in enumerate(entries):
        if entry in prescribed:
            rows[i], offsets[i] = {}, prescribed[entry]
    representatives = tuple(sorted({j for row in rows for j in row}))
    columns = {v: j for j, v in enumerate(representatives)}
    if not np.isfinite(offsets).all() or any(
        not np.isfinite(v) for row in rows for v in row.values()
    ):
        return reject("MPC_NUMERIC_RANGE", "Nonfinite Body mapping")
    return BodyReduction(
        dimension=model.dimension,
        rows=tuple(
            tuple(AffineTerm(column=columns[j], coefficient=v) for j, v in sorted(row.items()))
            for row in rows
        ),
        offsets=tuple(offsets),
        representatives=representatives,
        equations=tuple(equations),
        groups=tuple(groups),
    ), ()
