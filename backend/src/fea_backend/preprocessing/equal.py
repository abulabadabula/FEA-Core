"""Bounded independent Equal equations; affine classes preserve physical supports."""

from collections import defaultdict

from fea_backend.domain.equal import EqualEquation, EqualReduction
from fea_backend.domain.models import CanonicalModel, Dof, Issue


def compile_equal(
    model: CanonicalModel,
    active: dict[str, tuple[Dof, ...]],
    prescribed: dict[tuple[str, Dof], float],
    budget: int,
) -> tuple[EqualReduction | None, tuple[Issue, ...]]:
    issues: list[Issue] = []

    def reject(code: str, ids: tuple[str, ...], message: str) -> tuple[None, tuple[Issue, ...]]:
        issues.append(
            Issue(
                code=code, entity_ids=ids, message=message, pointer="/constraints", stage="physical"
            )
        )
        return None, tuple(issues)

    if not model.constraints:
        return None, ()
    if model.dimension != 2 or any(e.kind not in {"frame2d", "truss2d"} for e in model.elements):
        return reject(
            "UNSUPPORTED_FEATURE", (), "Offline Equal supports 2D frame/truss models only"
        )
    entries = [(n, d) for n in sorted(active) for d in active[n]]
    if len(entries) > 50_000:
        return reject(
            "MPC_RESOURCE_LIMIT", (), "Offline Equal supports at most 50000 original DOFs"
        )
    indices = {key: i for i, key in enumerate(entries)}
    parent = list(range(len(entries)))
    pairs: set[tuple[int, int]] = set()
    equations = []
    used = 0

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for c in sorted(model.constraints, key=lambda c: c.id):
        used += 1 + len(c.node_ids) * len(c.dofs)
        if used > budget:
            return reject("MPC_RESOURCE_LIMIT", (c.id,), "Equal compilation work budget exceeded")
        if c.kind != "Equal":
            return reject("UNSUPPORTED_FEATURE", (c.id,), "Diaphragm and Body are not enabled")
        if len(c.node_ids) < 2 or len(set(c.node_ids)) != len(c.node_ids) or not c.dofs:
            return reject(
                "MPC_INVALID_EQUATION", (c.id,), "Equal needs distinct nodes and nonempty DOFs"
            )
        if len(set(c.dofs)) != len(c.dofs):
            return reject("MPC_DUPLICATE_DOF", (c.id,), "Repeated Equal DOF")
        for dof in sorted(c.dofs, key=("UX", "UY", "UZ", "RX", "RY", "RZ").index):
            if any((n, dof) not in indices for n in c.node_ids):
                return reject(
                    "MPC_INACTIVE_DOF", (c.id, *c.node_ids), "Equal cannot create an inactive DOF"
                )
            primary = indices[c.node_ids[0], dof]
            for node in sorted(c.node_ids[1:]):
                used += 1
                if used > budget:
                    return reject(
                        "MPC_RESOURCE_LIMIT", (c.id,), "Equal compilation work budget exceeded"
                    )
                secondary = indices[node, dof]
                pair = min(primary, secondary), max(primary, secondary)
                if pair in pairs:
                    return reject(
                        "MPC_DUPLICATE_EQUATION",
                        (c.id,),
                        "Repeated Equal equation, including reversed direction",
                    )
                a, b = root(primary), root(secondary)
                if a == b:
                    return reject(
                        "MPC_REDUNDANT_EQUATION",
                        (c.id,),
                        "Equal cycle/redundancy would make equation forces indeterminate",
                    )
                parent[max(a, b)] = min(a, b)
                pairs.add(pair)
                equations.append(
                    EqualEquation(
                        constraint_id=c.id,
                        dof=dof,
                        primary_index=primary,
                        secondary_index=secondary,
                    )
                )
    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(len(entries)):
        groups[root(i)].append(i)
    columns: list[int | None] = [None] * len(entries)
    offsets = [0.0] * len(entries)
    representatives: list[int] = []
    for group in sorted(groups.values(), key=lambda g: g[0]):
        fixed = [(i, prescribed[entries[i]]) for i in group if entries[i] in prescribed]
        if len(fixed) > 1:
            code = (
                "MPC_PRESCRIBED_CONFLICT"
                if len({v for _, v in fixed}) > 1
                else "MPC_REDUNDANT_SUPPORT"
            )
            return reject(
                code,
                tuple(entries[i][0] for i, _ in fixed),
                "Equal class has conflicting prescribed values or redundant physical supports",
            )
        if fixed:
            for i in group:
                offsets[i] = fixed[0][1]
        else:
            column = len(representatives)
            representatives.append(group[0])
            for i in group:
                columns[i] = column
    return EqualReduction(
        column_map=tuple(columns),
        offsets=tuple(offsets),
        representatives=tuple(representatives),
        equations=tuple(equations),
    ), ()
