"""Small-displacement initial-force EB iteration, not a finite-rotation formulation."""

from typing import Any

import numpy as np
from scipy.sparse import coo_matrix

from fea_backend.domain.advanced3d import IterationRecord, PDeltaResult, PDeltaSettings
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.pdelta_diagnostics import PDeltaInstabilityDiagnostic
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import (
    check_cancel,
    constraint_actions,
    dependency,
    projection,
    solve_spd,
)
from fea_backend.solvers.native.advanced3d.responses import responses
from fea_backend.solvers.native.elements import Array, Condensation
from fea_backend.solvers.native.frame3d.kernel import MemberAssembly
from fea_backend.solvers.native.shell.kernel import assemble


class PDeltaNonconvergence(BackendError):
    """Diagnostic history only: never a successful nonlinear result."""

    def __init__(self, case_id: str, history: tuple[IterationRecord, ...]) -> None:
        last = history[-1]
        super().__init__(
            "PDELTA_NONCONVERGENCE",
            f"{case_id}: step {last.step}; du={last.displacement_change:.6g}, "
            f"residual={last.residual_relative:.6g}",
        )
        self.history = history
        self.case_id = case_id


class PDeltaInstability(BackendError):
    """Bound failed-step history only; never a successful response."""

    def __init__(self, diagnostic):
        super().__init__("ADVANCED_INSTABILITY", "Initial-force stiffness stability check refused")
        self.diagnostic = diagnostic


def geometric_stiffness(length: float, force_i: float, force_j: float) -> Array:
    """Integral N(x) (dv/dx)^2+(dw/dx)^2. Tension-positive linear axial field."""
    if not np.isfinite([length, force_i, force_j]).all() or length <= 0:
        raise BackendError("PDELTA_PARAMETERS", "Invalid geometric stiffness parameters")
    block = np.zeros((4, 4))
    # Cubic Hermite slopes squared times linear N: degree five, Gauss-3 exact.
    points, weights = np.polynomial.legendre.leggauss(3)
    for xi, weight in zip(points, weights, strict=True):
        t = (xi + 1) / 2
        slope = np.array(
            [
                (-6 * t + 6 * t * t) / length,
                1 - 4 * t + 3 * t * t,
                (6 * t - 6 * t * t) / length,
                -2 * t + 3 * t * t,
            ]
        )
        block += ((1 - t) * force_i + t * force_j) * np.outer(slope, slope) * length / 2 * weight
    result = np.zeros((12, 12))
    for slots, signs in (([1, 5, 7, 11], [1, 1, 1, 1]), ([2, 4, 8, 10], [1, -1, 1, -1])):
        result[np.ix_(slots, slots)] = (
            block * np.asarray(signs)[:, None] * np.asarray(signs)[None, :]
        )
    return result


def condense_initial_force(original: Array, released: tuple[int, ...]) -> Condensation:
    # Do NOT use the elastic double-hinge zero-block shortcut: Kg survives there.
    retained = tuple(i for i in range(12) if i not in released)
    stiffness = original.copy()
    if released:
        a, r = list(retained), list(released)
        kr = original[np.ix_(r, r)]
        coupling, _ = solve_spd(kr, original[np.ix_(r, a)])
        stiffness[:] = 0
        stiffness[np.ix_(a, a)] = original[np.ix_(a, a)] - original[np.ix_(a, r)] @ coupling
    return Condensation(original, stiffness, retained, released)


def solve_pdelta(
    model: AnalysisModel, settings: PDeltaSettings, *, cancelled: Any = None
) -> tuple[PDeltaResult, ...]:
    T = projection(model, settings.max_reduced_dofs)
    if any(e.kind != "frame3d" or e.formulation != "euler_bernoulli" for e in model.elements):
        raise BackendError(
            "PDELTA_ELEMENT_UNSUPPORTED", "Initial-force analysis currently requires EB frames"
        )
    if any(c not in {v.id for v in model.cases} for c in settings.case_ids):
        raise BackendError(
            "PDELTA_CASE_UNKNOWN", "Unknown independently solved static load combination"
        )
    output = []
    for case_id in settings.case_ids:
        check_cancel(cancelled)
        _, elastic_load, _, _, beams = assemble(model, (case_id,), False)
        joint_load = elastic_load.copy()
        for item in beams:
            joint_load[list(item.indices)] -= item.transform.T @ item.condensation.loads(item.load)

        def state(
            u: Array,
            factor: float,
            joint_load: Array = joint_load,
            beams: tuple[MemberAssembly, ...] = beams,
        ) -> tuple[Any, Array, dict[str, tuple[Any, Array]]]:
            rows: list[int] = []
            cols: list[int] = []
            values: list[float] = []
            f = factor * joint_load.copy()
            records: dict[str, tuple[Any, Array]] = {}
            for item in beams:
                e = item.segment.parent
                L = item.segment.end - item.segment.start
                local = item.transform @ u[list(item.indices)]
                mean = item.rigidities[0] * (local[6, 0] - local[0, 0]) / L
                qx = factor * item.q[0, 0]
                kg = geometric_stiffness(L, mean + qx * L / 2, mean - qx * L / 2)
                condensation = condense_initial_force(
                    item.condensation.original + kg, item.condensation.released
                )
                block = item.transform.T @ condensation.stiffness @ item.transform
                indices = item.indices
                rows.extend(np.repeat(indices, 12).tolist())
                cols.extend(np.tile(indices, 12).tolist())
                values.extend(block.ravel().tolist())
                load = factor * item.load
                f[list(indices)] += item.transform.T @ condensation.loads(load)
                records[e.analysis_id] = condensation, load
            K = coo_matrix((values, (rows, cols)), shape=(len(u), len(u))).tocsr()
            return K, f, records

        u = np.zeros_like(elastic_load)
        history = []
        if settings.load_steps * settings.max_iterations * len(settings.case_ids) > 100000:
            raise BackendError("PDELTA_RESOURCE_LIMIT", "Iteration-history budget exceeded")
        for step in range(1, settings.load_steps + 1):
            factor = step / settings.load_steps
            converged = False
            for iteration in range(1, settings.max_iterations + 1):
                check_cancel(cancelled)
                phase = "initial_force_assembly"
                try:
                    K, f, _ = state(u, factor)
                    phase = "reduced_solve"
                    q, condition = solve_spd((T.T @ K @ T).toarray(), np.asarray(T.T @ f))
                    updated = np.asarray(T @ q)
                    phase = "updated_assembly"
                    Knew, fnew, _ = state(updated, factor)
                    residual = np.asarray(T.T @ (Knew @ updated - fnew))
                    norm = max(
                        float(np.linalg.norm(T.T @ fnew)),
                        float(np.linalg.norm(T.T @ Knew @ updated)),
                        1e-300,
                    )
                    error = float(np.linalg.norm(residual)) / norm
                    length_scale = (
                        model.spatial_reduction.rotation_length_scale if model.spatial_reduction else 1
                    )
                    units = np.array(
                        [length_scale if e.dof.startswith("R") else 1 for e in model.dof_map.entries]
                    )[:, None]
                    change = float(np.linalg.norm(units * (updated - u))) / max(
                        float(np.linalg.norm(units * updated)), 1e-12
                    )
                    history.append(
                        IterationRecord(
                            step=step,
                            iteration=iteration,
                            load_factor=factor,
                            displacement_change=change,
                            residual_relative=error,
                            scaled_stiffness_condition=condition,
                        )
                    )
                    u = updated
                    if (
                        change <= settings.displacement_tolerance
                        and error <= settings.residual_tolerance
                    ):
                        # Recheck the updated matrix, including stability, before accepting.
                        phase = "final_stability_check"
                        solve_spd((T.T @ Knew @ T).toarray(), np.zeros(T.shape[1]))
                        converged = True
                        break
                except BackendError as exc:
                    if exc.code != "ADVANCED_INSTABILITY":
                        raise
                    raise PDeltaInstability(PDeltaInstabilityDiagnostic(case_id=case_id,
                        failed_step=step, last_converged_step=step - 1, failed_iteration=iteration,
                        load_factor=factor, failure_phase=phase,
                        iterations=tuple(r for r in history if r.step == step))) from exc
            if not converged:
                raise PDeltaNonconvergence(case_id, tuple(history))
        K, f, records = state(u, 1.0)
        residual = np.asarray(K @ u - f)
        support, constraint = constraint_actions(model, residual)
        actions = {}
        for item in beams:
            e = item.segment.parent
            condensation, load = records[e.analysis_id]
            local = condensation.recover(item.transform @ u[list(item.indices)], load)
            actions[e.analysis_id] = condensation.original @ local - load
        channels, values = responses(model, u, residual, beam_actions=actions)
        output.append(
            PDeltaResult(
                case_id=case_id,
                dependency_hash=dependency(model, settings, case_id),
                settings=settings,
                history=tuple(history),
                displacements=tuple(u[:, 0]),
                support_reactions=tuple(support[:, 0]),
                constraint_actions=tuple(constraint[:, 0]),
                channels=channels,
                values=tuple(values[:, 0]),
            )
        )
    return tuple(output)
