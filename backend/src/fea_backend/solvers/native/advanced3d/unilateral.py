"""Native axial active-set assembly, with mechanism/cycle refusal and independent cases."""

from typing import Any

import numpy as np

from fea_backend.domain.serialization import contract_hash
from fea_backend.domain.unilateral import UnilateralInput
from fea_backend.errors import BackendError
from fea_backend.domain.axial_diagnostics import AxialFailureDiagnostic, AxialFailureIteration
from fea_backend.solvers.native.advanced3d.common import check_cancel, source_hash


class AxialNumericalError(BackendError):
    def __init__(self, diagnostic: AxialFailureDiagnostic):
        super().__init__(diagnostic.error_code, 'Unilateral trial failed; no committed response')
        self.diagnostic = diagnostic


def solve_unilateral(definition: UnilateralInput, *, cancelled: Any = None) -> dict[str, Any]:
    definition = UnilateralInput.model_validate(definition.model_dump(mode="json"))
    runtime = source_hash()
    count = 3 * len(definition.nodes)
    lookup = {node.id: i for i, node in enumerate(definition.nodes)}
    free = np.array([3 * i + d for i, n in enumerate(definition.nodes)
                     for d, fixed in enumerate(n.restrained) if not fixed], dtype=int)
    if len(free) > 300 or not len(free):
        raise BackendError("UNILATERAL_DOF_LIMIT", "Require between 1 and 300 free translations")
    B = np.zeros((len(definition.members), count))
    stiffness = np.zeros(len(definition.members))
    for i, member in enumerate(definition.members):
        a, b = lookup[member.node_i], lookup[member.node_j]
        delta = (np.asarray(definition.nodes[b].coordinates_m)
                 - np.asarray(definition.nodes[a].coordinates_m))
        length = float(np.linalg.norm(delta))
        if length <= 0:
            raise BackendError("UNILATERAL_ZERO_LENGTH", "Coincident axial endpoints", member.id)
        B[i, 3 * a:3 * a + 3], B[i, 3 * b:3 * b + 3] = -delta / length, delta / length
        stiffness[i] = member.axial_rigidity_n / length
    results = []
    for case in definition.cases:
        # Start every combination independently; all-active is only a trial state.
        active = np.ones(len(definition.members), dtype=bool)
        visited: set[tuple[bool, ...]] = set()
        history = []
        def failure(code, iteration):
            summaries = []
            for row in history[-8:]:
                changed = [m.id for m, old, new in zip(definition.members, row['trial_active'], row['active'], strict=True) if old != new]
                summaries.append(AxialFailureIteration(iteration=row['iteration'], residual_n=row['residual_n'],
                    trial_active_count=sum(row['trial_active']), active_count=sum(row['active']),
                    changed_member_count=len(changed), changed_member_ids=tuple(changed[:16])))
            inactive = [m.id for m, value in zip(definition.members, active, strict=True) if not value]
            return AxialNumericalError(AxialFailureDiagnostic(error_code=code, case_id=case.id,
                failed_iteration=iteration, completed_iterations=len(history), member_count=len(active),
                active_member_count=int(np.count_nonzero(active)), inactive_member_ids=tuple(inactive[:16]), history=tuple(summaries)))
        external = np.zeros(count)
        for load in case.loads:
            start = 3 * lookup[load.node_id]
            external[start:start + 3] += load.force_n
        for iteration in range(definition.max_iterations):
            check_cancel(cancelled)
            signature = tuple(bool(x) for x in active)
            if signature in visited:
                raise failure("UNILATERAL_STATE_CYCLE", iteration)
            visited.add(signature)
            K = B.T @ ((stiffness * active)[:, None] * B)
            reduced = K[np.ix_(free, free)]
            # Cholesky refuses a mechanism. No weak springs or omitted free DOFs.
            try:
                diagonal = np.diag(reduced)
                if np.any(diagonal <= 0):
                    raise np.linalg.LinAlgError("Unrestrained translation")
                scale = 1 / np.sqrt(diagonal)
                normalized = reduced * scale[:, None] * scale[None, :]
                eigenvalues = np.linalg.eigvalsh(normalized)
                if eigenvalues[0] <= eigenvalues[-1] / 1e12:
                    raise np.linalg.LinAlgError("Singular or ill-conditioned active tangent")
                L = np.linalg.cholesky(normalized)
                u = np.zeros(count)
                u[free] = scale * np.linalg.solve(L.T, np.linalg.solve(L, scale * external[free]))
            except np.linalg.LinAlgError as exc:
                raise failure("UNILATERAL_MECHANISM", iteration) from exc
            extensions = B @ u
            updated = active.copy()
            for i, member in enumerate(definition.members):
                sign = 1 if member.behavior == "tension_only" else -1
                if member.behavior == "bilateral":
                    continue
                signed = sign * extensions[i]
                if signed > definition.extension_tolerance_m:
                    updated[i] = True
                elif signed < -definition.extension_tolerance_m:
                    updated[i] = False
            forces = stiffness * extensions * updated
            residual = B.T @ forces - external
            error = float(np.max(np.abs(residual[free])))
            history.append(dict(iteration=iteration, trial_active=list(signature), active=updated.tolist(), residual_n=error))
            wrong_sign = any(
                (m.behavior == "tension_only" and forces[i] < -definition.force_tolerance_n)
                or (m.behavior == "compression_only" and forces[i] > definition.force_tolerance_n)
                for i, m in enumerate(definition.members)
            )
            if np.array_equal(updated, active) and error <= definition.force_tolerance_n and not wrong_sign:
                if not np.isfinite(u).all() or not np.isfinite(forces).all():
                    raise BackendError("NONFINITE_RESULT", "Nonfinite axial response")
                reactions = residual.copy()
                reactions[free] = 0
                results.append(dict(
                    case_id=case.id, displacements_m=u.reshape((-1, 3)).tolist(),
                    support_reactions_n=reactions.reshape((-1, 3)).tolist(),
                    member_forces_n=forces.tolist(), member_active=updated.tolist(), history=history,
                    member_extensions_m=extensions.tolist(),
                ))
                break
            active = updated
        else:
            raise failure("UNILATERAL_NONCONVERGENCE", definition.max_iterations - 1)
    check_cancel(cancelled)
    if runtime != source_hash():
        raise BackendError("RUNTIME_SOURCE_CHANGED", "Source changed during axial solve")
    return dict(
        schema_version="fea-unilateral-result/1", execution="local_numerical_api",
        kinematics="small_strain_axial_only", input_hash=contract_hash(definition),
        runtime_source_hash=runtime, node_ids=list(lookup),
        member_ids=[m.id for m in definition.members], results=results,
    )
