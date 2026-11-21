"""Disjoint XY groups: three rigid coordinates, independent physical support equations."""

import numpy as np
from scipy.linalg import qr

from fea_backend.domain.diaphragm import (
    AffineTerm,
    DiaphragmEquation,
    DiaphragmGroup,
    DiaphragmNode,
    DiaphragmReduction,
)
from fea_backend.domain.models import CanonicalModel, Dof, Issue


def compile_diaphragm(
    model: CanonicalModel,
    active: dict[str, tuple[Dof, ...]],
    prescribed: dict[tuple[str, Dof], float],
    budget: int,
    tolerance: float,
) -> tuple[DiaphragmReduction | None, tuple[Issue, ...]]:
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            return _compile(model, active, prescribed, budget, tolerance)
    except (FloatingPointError, OverflowError, np.linalg.LinAlgError):
        return None, (
            Issue(
                code="MPC_NUMERIC_RANGE",
                message="Unsafe diaphragm support/offset arithmetic",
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
) -> tuple[DiaphragmReduction | None, tuple[Issue, ...]]:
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
    if len(entries) > 50_000:
        return reject("MPC_RESOURCE_LIMIT", "Diaphragm original DOF budget exceeded")
    indices = {v: i for i, v in enumerate(entries)}
    nodes = {n.id: n for n in model.nodes}
    rows: list[dict[int, float]] = [
        {i: 1.0} if v not in prescribed else {} for i, v in enumerate(entries)
    ]
    offsets = [prescribed.get(v, 0.0) for v in entries]
    equations, groups = [], []
    occupied: set[str] = set()
    signatures = set()
    used = 0
    for c in sorted(model.constraints, key=lambda c: c.id):
        used += 1 + 3 * len(c.node_ids)
        if used > budget:
            return reject(
                "MPC_RESOURCE_LIMIT", "Diaphragm compilation work budget exceeded", (c.id,)
            )
        if c.kind != "Diaphragm":
            return reject(
                "UNSUPPORTED_FEATURE",
                "This policy supports only disjoint XY diaphragm groups",
                (c.id,),
            )
        definition = c.diaphragm
        if definition is None:
            return reject(
                "DIAPHRAGM_REFERENCE_REQUIRED",
                "Explicit XY diaphragm reference node required",
                (c.id,),
            )
        if (
            len(c.node_ids) < 2
            or len(set(c.node_ids)) != len(c.node_ids)
            or definition.reference_node_id not in c.node_ids
            or any(n not in nodes for n in c.node_ids)
        ):
            return reject(
                "MPC_INVALID_EQUATION",
                "Distinct existing nodes must include the reference",
                (c.id,),
            )
        if len(set(c.dofs)) != len(c.dofs):
            return reject("MPC_DUPLICATE_DOF", "Repeated diaphragm DOF", (c.id,))
        if set(c.dofs) != {"UX", "UY"}:
            return reject(
                "UNSUPPORTED_FEATURE",
                "XY diaphragm constrains UX/UY; slave rotations remain independent",
                (c.id,),
            )
        reference = nodes[definition.reference_node_id]
        if any(
            abs(nodes[n].coordinates[2] - reference.coordinates[2]) > tolerance for n in c.node_ids
        ):
            return reject(
                "DIAPHRAGM_NOT_COPLANAR", "XY diaphragm nodes must share reference Z", (c.id,)
            )
        if model.dimension != 2 or any(
            e.kind not in {"frame2d", "truss2d"} for e in model.elements
        ):
            return reject(
                "UNSUPPORTED_FEATURE", "Offline XY diaphragm supports 2D frame/truss only", (c.id,)
            )
        signature = reference.id, tuple(sorted(c.node_ids))
        if signature in signatures:
            return reject("MPC_DUPLICATE_EQUATION", "Repeated diaphragm group", (c.id,))
        if occupied & set(c.node_ids):
            return reject(
                "MPC_OVERLAPPING_GROUP",
                "Overlapping/cyclic diaphragm groups are not enabled",
                (c.id,),
            )
        signatures.add(signature)
        occupied.update(c.node_ids)
        if (
            any((n, d) not in indices for n in c.node_ids for d in ("UX", "UY"))
            or (reference.id, "RZ") not in indices
        ):
            return reject(
                "MPC_INACTIVE_DOF",
                "Reference needs active UX/UY/RZ and all slaves need UX/UY",
                (c.id,),
            )
        refs = (
            indices[reference.id, "UX"],
            indices[reference.id, "UY"],
            indices[reference.id, "RZ"],
        )
        points = tuple(
            DiaphragmNode(
                node_id=n,
                ux_index=indices[n, "UX"],
                uy_index=indices[n, "UY"],
                delta_xy=(
                    nodes[n].coordinates[0] - reference.coordinates[0],
                    nodes[n].coordinates[1] - reference.coordinates[1],
                ),
            )
            for n in sorted(c.node_ids)
        )
        length = max(abs(v) for p in points for v in p.delta_xy)
        if length <= tolerance:
            return reject(
                "DIAPHRAGM_DEGENERATE", "Diaphragm needs a finite nonzero in-plane span", (c.id,)
            )
        basis = {refs[2]: np.array([0.0, 0.0, 1 / length])}
        for point in points:
            dx, dy = point.delta_xy
            basis[point.ux_index] = np.array([1.0, 0.0, -dy / length])
            basis[point.uy_index] = np.array([0.0, 1.0, dx / length])
            if point.node_id != reference.id:
                for dof, index, master, arm in (
                    ("UX", point.ux_index, refs[0], -dy),
                    ("UY", point.uy_index, refs[1], dx),
                ):
                    equations.append(
                        DiaphragmEquation(
                            constraint_id=c.id,
                            dof=dof,
                            slave_index=index,
                            reference_index=master,
                            rotation_index=refs[2],
                            rotation_coefficient=arm,
                        )
                    )
        fixed = tuple(i for i in sorted(basis) if entries[i] in prescribed)
        g0 = np.zeros(3)
        null = np.eye(3)
        free = list(range(3))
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
                    "Diaphragm physical supports conflict or are numerically redundant",
                    (c.id,),
                )
            _, _, pivot_order = qr(a, mode="economic", pivoting=True)
            pivots = list(pivot_order[: len(fixed)])
            free = [j for j in range(3) if j not in pivots]
            null = np.zeros((3, len(free)))
            null[free, np.arange(len(free))] = 1
            g0[pivots] = np.linalg.solve(a[:, pivots], b)
            null[pivots] = np.linalg.solve(a[:, pivots], -a[:, free])
        coordinate_scales = np.array([1.0, 1.0, length])
        for index, row in basis.items():
            coefficients = row @ null * coordinate_scales[free]
            rows[index] = {
                refs[j]: float(value)
                for j, value in zip(free, coefficients, strict=True)
                if value != 0
            }
            offsets[index] = float(row @ g0)
        for j in free:
            rows[refs[j]], offsets[refs[j]] = {refs[j]: 1.0}, 0.0
        groups.append(
            DiaphragmGroup(
                constraint_id=c.id,
                reference_node_id=reference.id,
                reference_coordinates=reference.coordinates,
                reference_indices=refs,
                nodes=points,
                support_indices=fixed,
                length_scale=length,
            )
        )
    # Enforce the explicitly declared physical rows exactly after small-system elimination.
    for i, entry in enumerate(entries):
        if entry in prescribed:
            rows[i], offsets[i] = {}, prescribed[entry]
    representatives = tuple(sorted({j for row in rows for j in row}))
    columns = {index: j for j, index in enumerate(representatives)}
    if not np.isfinite(offsets).all() or any(
        not np.isfinite(v) for row in rows for v in row.values()
    ):
        return reject("MPC_NUMERIC_RANGE", "Nonfinite diaphragm affine mapping")
    return DiaphragmReduction(
        rows=tuple(
            tuple(AffineTerm(column=columns[j], coefficient=v) for j, v in sorted(row.items()))
            for row in rows
        ),
        offsets=tuple(offsets),
        representatives=representatives,
        equations=tuple(equations),
        groups=tuple(groups),
    ), ()
