"""Load/displacement continuation and implicit direct integration of material nonlinearity."""

from typing import Any

import numpy as np
from scipy.linalg import eigh

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.inelastic3d import DirectHistorySettings, StaticPathSettings, TimeGrid
from fea_backend.errors import BackendError, MaterialStaticNumericalError
from fea_backend.domain.material_static_diagnostics import MaterialStaticStepDiagnostic
from fea_backend.solvers.native.advanced3d.common import (
    check_cancel,
    constraint_actions,
    dependency,
)
from fea_backend.solvers.native.advanced3d.inelastic_model import InelasticAssembly
from fea_backend.solvers.native.advanced3d.mass import assemble_mass
from fea_backend.solvers.native.elements import Array


def acceleration(grid: TimeGrid) -> tuple[Array, Array]:
    times = np.arange(grid.steps + 1) * grid.dt
    values = np.zeros((len(times), 3))
    for excitation in grid.excitations:
        points = np.asarray(excitation.function.points)
        if excitation.extrapolation == "reject" and (
            times[0] < points[0, 0] or times[-1] > points[-1, 0]
        ):
            raise BackendError(
                "HISTORY_TIME_RANGE", "Time grid extends outside acceleration record"
            )
        values[:, ("UX", "UY", "UZ").index(excitation.direction)] = (
            np.interp(times, points[:, 0], points[:, 1], left=0, right=0) * excitation.scale_m_s2
        )
    return np.asarray(times, dtype=np.float64), values


def linear_solve(K: Array, rhs: Array) -> Array:
    # General bordered tangents can be indefinite or have zero diagonal entries.
    scale = 1 / np.sqrt(np.maximum(np.max(np.abs(K), axis=1), 1e-300))
    normalized = K * scale[:, None] * scale[None, :]
    try:
        answer = scale * np.linalg.solve(normalized, scale * rhs)
    except np.linalg.LinAlgError as exc:
        raise BackendError(
            "NONLINEAR_SINGULAR_TANGENT", "No unique incremental equilibrium"
        ) from exc
    if not np.isfinite(answer).all():
        raise BackendError("NONFINITE_RESULT", "Nonfinite nonlinear increment")
    return np.asarray(answer)


def reaction_record(model: AnalysisModel, residual: Array) -> dict[str, Any]:
    support, mpc = constraint_actions(model, residual[:, None])
    wrench = np.zeros(6)
    lookup = {node.source_id: np.asarray(node.coordinates) for node in model.nodes}
    for entry in model.dof_map.entries:
        j = ("UX", "UY", "UZ", "RX", "RY", "RZ").index(entry.dof)
        value = support[entry.index, 0]
        wrench[j] += value
        if j < 3:
            force = np.zeros(3)
            force[j] = value
            wrench[3:] += np.cross(lookup[entry.node_id], force)
    return dict(
        support_actions=support[:, 0].tolist(),
        constraint_actions=mpc[:, 0].tolist(),
        base_wrench_global_origin=wrench.tolist(),
    )


def static_path(
    model: AnalysisModel, settings: StaticPathSettings, *, cancelled: Any = None
) -> dict[str, Any]:
    if (len(settings.targets) + settings.preload_steps) * settings.newton.max_iterations > 100000:
        raise BackendError("INELASTIC_RESOURCE_LIMIT", "Static iteration-history budget exceeded")
    system = InelasticAssembly(model, settings.constitutive)
    if (len(settings.targets) + settings.preload_steps) * (
        system.nphysical + 6 * len(system.points)
    ) > 2_000_000:
        raise BackendError("INELASTIC_RESOURCE_LIMIT", "Nonlinear history output budget exceeded")
    P = system.load(settings.case_id)
    physical_P = system.physical_load(settings.case_id)
    physical_gravity = (
        system.physical_load(settings.preload_case_id)
        if settings.preload_case_id
        else np.zeros(system.nphysical)
    )
    gravity = (
        system.load(settings.preload_case_id) if settings.preload_case_id else np.zeros(system.size)
    )
    if np.linalg.norm(P) == 0:
        raise BackendError("PUSHOVER_ZERO_PATTERN", "Control pattern has no generalized load")
    control = None
    if settings.control == "displacement":
        entry = next(
            (
                e
                for e in model.dof_map.entries
                if e.node_id == settings.control_node and e.dof == settings.control_dof
            ),
            None,
        )
        if entry is None or not np.any(system.T[entry.index]):
            raise BackendError(
                "PUSHOVER_CONTROL_FIXED", "Control DOF is absent or fully restrained"
            )
        control = system.T[entry.index]
    state = system.initial
    q = np.zeros(system.size)
    load_factor = 0.0
    records, iterations = [], []
    def failure(code, iteration):
        rows = [r for r in iterations if r['step'] == step]
        return MaterialStaticNumericalError(MaterialStaticStepDiagnostic(error_code=code,
            case_id=settings.preload_case_id if phase == 'preload' else settings.case_id,
            phase=phase, target=target, failed_step=step, last_committed_step=len(records)-1,
            failed_iteration=iteration, recorded_iterations=len(rows), iterations=tuple(rows[-8:]),
            hinge_count=len(settings.constitutive.hinges), hinge_ids=tuple(h.id for h in settings.constitutive.hinges[:16])))
    schedule = (
        [("preload", i / settings.preload_steps) for i in range(1, settings.preload_steps + 1)]
        if settings.preload_case_id
        else []
    ) + [("path", t) for t in settings.targets]
    for step, (phase, target) in enumerate(schedule):
        fixed = target * gravity if phase == "preload" else gravity
        displacement_control = phase == "path" and control is not None
        if not displacement_control:
            load_factor = 0.0 if phase == "preload" else target
        else:
            # Move the trial to the new affine displacement-control surface.
            # Line search then globalizes equilibrium correction on that surface;
            # the old committed material state remains untouched by the predictor.
            assert control is not None
            direction = control / system.coordinate_scale**2
            q = q + direction * ((target - float(control @ q)) / float(control @ direction))
        change = float("inf")
        for iteration in range(settings.newton.max_iterations):
            check_cancel(cancelled)
            try:
                force, K, trial, observations = system.trial(q, state)
                external = fixed + load_factor * P
                residual = external - force
                error = float(
                    np.linalg.norm(residual) / max(np.linalg.norm(force), np.linalg.norm(external), 1.0)
                )
                control_error = float(target - control @ q) if displacement_control else 0.0
                iterations.append(
                    dict(step=step, iteration=iteration, residual=error, control_error=control_error,
                         displacement_change=change if np.isfinite(change) else None,
                         accepted_fraction=None)
                )
                if (
                    error <= settings.newton.force_tolerance
                    and change <= settings.newton.displacement_tolerance
                    and abs(control_error)
                    <= settings.newton.displacement_tolerance * max(abs(target), 1.0)
                ):
                    state = trial
                    break
                if displacement_control:
                    assert control is not None
                    matrix = np.block([[K, -P[:, None]], [control[None, :], np.zeros((1, 1))]])
                    increment = linear_solve(matrix, np.r_[residual, control_error])
                    delta_factor = float(increment[-1])
                    delta = increment[:-1]
                else:
                    delta = linear_solve(K, residual)
                    delta_factor = 0.0
                force_scale = max(float(np.linalg.norm(force)), float(np.linalg.norm(external)), 1.0)
                control_scale = max(abs(target), abs(float(control @ q)) if displacement_control else 0.0, 1e-12)
                merit = float(np.linalg.norm(residual)) / force_scale + abs(control_error) / control_scale
                for reduction in range(settings.line_search_reductions):
                    check_cancel(cancelled)
                    fraction = 0.5 ** reduction
                    candidate = q + fraction * delta
                    candidate_factor = load_factor + fraction * delta_factor
                    candidate_force = system.trial(candidate, state)[0]
                    candidate_error = fixed + candidate_factor * P - candidate_force
                    candidate_control = float(target - control @ candidate) if displacement_control else 0.0
                    candidate_merit = float(np.linalg.norm(candidate_error)) / force_scale + abs(candidate_control) / control_scale
                    if np.isfinite(candidate_merit) and candidate_merit <= (1 - 1e-4 * fraction) * merit + 1e-12:
                        q, load_factor = candidate, candidate_factor
                        delta = fraction * delta
                        iterations[-1]["accepted_fraction"] = fraction
                        break
                else:
                    raise BackendError("NONLINEAR_LINE_SEARCH", f"Static trial at step {step} failed to reduce equilibrium/control residual")
                change = float(
                    np.linalg.norm(delta * system.coordinate_scale)
                    / max(np.linalg.norm(q * system.coordinate_scale), 1e-12)
                )
            except BackendError as exc:
                if exc.code not in {'NONLINEAR_LINE_SEARCH', 'NONLINEAR_SINGULAR_TANGENT'}:
                    raise
                raise failure(exc.code, iteration) from exc
        else:
            raise failure("NONLINEAR_NONCONVERGENCE", settings.newton.max_iterations-1)
        records.append(
            dict(
                step=step,
                phase=phase,
                target=target,
                load_factor=load_factor,
                control_displacement=float(control @ q) if control is not None else None,
                displacements=(system.T @ q).tolist(),
                internal_coordinates=q[system.nfree :].tolist(),
                constitutive=observations,
                residual=error,
                **reaction_record(
                    model,
                    system.physical_force(q, observations)
                    - (target * physical_gravity if phase == "preload" else physical_gravity)
                    - load_factor * physical_P,
                ),
            )
        )
    return dict(
        id=settings.id,
        analysis="material_nonlinear_static",
        algorithm="native-material-static-armijo/2",
        support_basis="equilibrium_actions_including_constraint_actions",
        kinematics="small_strain_fixed_geometry",
        dependency_hash=dependency(model, settings),
        settings=settings.model_dump(mode="json"),
        samples=records,
        iterations=iterations,
    )


def direct_history(
    model: AnalysisModel, settings: DirectHistorySettings, *, cancelled: Any = None,
    committed_observer: Any = None,
    iteration_observer: Any = None,
) -> dict[str, Any]:
    if settings.grid.steps * settings.newton.max_iterations > 100000:
        raise BackendError("HISTORY_RESOURCE_LIMIT", "Direct iteration-history budget exceeded")
    system = InelasticAssembly(model, settings.constitutive)
    times, ground = acceleration(settings.grid)
    if (settings.grid.steps + 1) * (3 * system.nphysical + 6 * len(system.points)) > 2_000_000:
        raise BackendError("HISTORY_RESOURCE_LIMIT", "Direct integration output budget exceeded")
    mass = assemble_mass(model, settings.mass).matrix
    M = np.asarray(system.T.T @ mass @ system.T)
    influence = np.array(
        [[float(e.dof == d) for d in ("UX", "UY", "UZ")] for e in model.dof_map.entries]
    )
    B = np.asarray(system.T.T @ mass @ influence)
    C = settings.damping_mass_per_s * M
    force, K, state, initial_observations = system.trial(np.zeros(system.size), system.initial)
    # DAE initial acceleration: satisfy mass equilibrium AND massless tangent compatibility.
    values, vectors = eigh(M)
    active = values > max(float(values[-1]), 1e-300) * len(values) * 32 * np.finfo(float).eps
    if not np.any(active):
        raise BackendError("MASS_NO_DYNAMIC_DOF", "No accessible dynamic mass")
    V, Z = vectors[:, active], vectors[:, ~active]
    q, v = np.zeros(system.size), np.zeros(system.size)
    a = V @ ((V.T @ (-B @ ground[0])) / values[active])
    if Z.shape[1]:
        a += Z @ linear_solve(Z.T @ K @ Z, -Z.T @ K @ a)
    dt = settings.grid.dt
    samples = []
    step_iterations = []
    lower = np.full(system.nphysical, np.inf)
    upper = np.full(system.nphysical, -np.inf)
    lower_steps = np.zeros(system.nphysical, dtype=int)
    upper_steps = np.zeros(system.nphysical, dtype=int)
    max_error = 0.0
    other_extrema = {
        field: dict(
            minima=np.full(system.nphysical, np.inf),
            maxima=np.full(system.nphysical, -np.inf),
            minimum_internal_steps=np.zeros(system.nphysical, dtype=int),
            maximum_internal_steps=np.zeros(system.nphysical, dtype=int),
        )
        for field in ("velocities", "relative_accelerations", "absolute_accelerations")
    }

    def sample(step: int, observations: Any, step_error: float = 0.0, iteration_count: int = 0) -> None:
        if committed_observer is not None:
            committed_observer(step, q, v, a, observations, step_error, iteration_count)
        displacement = system.T @ q
        relative = system.T @ a
        velocity = system.T @ v
        absolute = relative + influence @ ground[step]
        for field, values in (
            ("velocities", velocity), ("relative_accelerations", relative),
            ("absolute_accelerations", absolute),
        ):
            extrema = other_extrema[field]
            smaller, larger = values < extrema["minima"], values > extrema["maxima"]
            extrema["minimum_internal_steps"][smaller] = step
            extrema["maximum_internal_steps"][larger] = step
            np.minimum(extrema["minima"], values, out=extrema["minima"])
            np.maximum(extrema["maxima"], values, out=extrema["maxima"])
        smaller, larger = displacement < lower, displacement > upper
        lower_steps[smaller], upper_steps[larger] = step, step
        lower[smaller], upper[larger] = displacement[smaller], displacement[larger]
        if step % settings.grid.output_stride == 0 or step == settings.grid.steps:
            samples.append(
                dict(
                    step=step,
                    time=float(times[step]),
                    displacements=displacement.tolist(),
                    velocities=velocity.tolist(),
                    relative_accelerations=relative.tolist(),
                    absolute_accelerations=absolute.tolist(),
                    constitutive=observations,
                    **reaction_record(
                        model,
                        system.physical_force(q, observations)
                        + mass @ (relative + influence @ ground[step])
                        + settings.damping_mass_per_s * mass @ (system.T @ v),
                    ),
                )
            )

    sample(0, initial_observations)
    for step in range(1, len(times)):
        predicted_q = q + dt * v + dt * dt / 4 * a
        predicted_v = v + dt / 2 * a
        trial_q = predicted_q.copy()
        change = float("inf")
        for _iteration in range(settings.newton.max_iterations):
            check_cancel(cancelled)
            if iteration_observer is not None:
                iteration_observer(step, _iteration, None, change, None)
            trial_a = 4 / dt**2 * (trial_q - predicted_q)
            trial_v = predicted_v + dt / 2 * trial_a
            force, K, trial, observations = system.trial(trial_q, state)
            applied = -B @ ground[step]
            residual = applied - force - M @ trial_a - C @ trial_v
            error = float(
                np.linalg.norm(residual)
                / max(
                    np.linalg.norm(applied), np.linalg.norm(force), np.linalg.norm(M @ trial_a), 1.0
                )
            )
            if iteration_observer is not None:
                iteration_observer(step, _iteration, error, change, None)
            if (
                error <= settings.newton.force_tolerance
                and change <= settings.newton.displacement_tolerance
            ):
                state, q, v, a = trial, trial_q, trial_v, trial_a
                max_error = max(max_error, error)
                step_iterations.append(_iteration + 1)
                break
            delta = linear_solve(K + 4 / dt**2 * M + 2 / dt * C, residual)
            # Change only the Newton trial, never the physical time step or load.
            for backtrack in range(20):
                fraction = 0.5**backtrack
                candidate = trial_q + fraction * delta
                candidate_a = 4 / dt**2 * (candidate - predicted_q)
                candidate_v = predicted_v + dt / 2 * candidate_a
                candidate_force, _, _, _ = system.trial(candidate, state)
                candidate_residual = applied - candidate_force - M @ candidate_a - C @ candidate_v
                if (
                    np.linalg.norm(candidate_residual)
                    <= (1 - 1e-4 * fraction) * np.linalg.norm(residual) + 1e-12
                ):
                    trial_q = candidate
                    delta *= fraction
                    if iteration_observer is not None:
                        iteration_observer(step, _iteration, error, change, fraction)
                    break
            else:
                raise BackendError(
                    "NONLINEAR_LINE_SEARCH", "Direct Newton trial failed to reduce residual"
                )
            change = float(
                np.linalg.norm(delta * system.coordinate_scale)
                / max(np.linalg.norm(trial_q * system.coordinate_scale), 1e-12)
            )
        else:
            raise BackendError(
                "NONLINEAR_NONCONVERGENCE",
                f"No committed result: history step {step}, residual {error:.6g}",
            )
        sample(step, observations, error, _iteration + 1)
    return dict(
        id=settings.id,
        analysis="nonlinear_direct_time_history",
        integrator="newmark_average_acceleration/1",
        kinematics="small_strain_fixed_geometry",
        dependency_hash=dependency(model, settings),
        settings=settings.model_dump(mode="json"),
        samples=samples,
        max_residual=max_error,
        step_iterations=step_iterations,
        internal_step_extrema={
            field: {
                **{key: value.tolist() for key, value in extrema.items()},
                "minimum_internal_times": times[extrema["minimum_internal_steps"]].tolist(),
                "maximum_internal_times": times[extrema["maximum_internal_steps"]].tolist(),
            }
            for field, extrema in other_extrema.items()
        },
        displacement_extrema=dict(
            minima=lower.tolist(),
            maxima=upper.tolist(),
            minimum_internal_steps=lower_steps.tolist(),
            maximum_internal_steps=upper_steps.tolist(),
            minimum_internal_times=times[lower_steps].tolist(),
            maximum_internal_times=times[upper_steps].tolist(),
        ),
    )
