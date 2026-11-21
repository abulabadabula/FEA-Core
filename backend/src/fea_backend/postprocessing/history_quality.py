"""Recompute modal-history equilibrium and output recovery from saved modal coordinates."""

from typing import Any

import numpy as np

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.inelastic3d import ModalHistorySettings
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import check_cancel
from fea_backend.solvers.native.advanced3d.modal import ModalState
from fea_backend.solvers.native.advanced3d.nonlinear import acceleration
from fea_backend.solvers.native.advanced3d.responses import responses


def verify_history(
    model: AnalysisModel, settings: ModalHistorySettings, state: ModalState,
    result: dict[str, Any], *, cancelled: Any = None,
) -> dict[str, Any]:
    times, ground = acceleration(settings.grid)
    q = np.asarray(result["modal_coordinates"], dtype=np.float64)
    n, dt = len(state.result.modes), settings.grid.dt
    if q.shape != (len(times), n) or not np.isfinite(q).all():
        raise BackendError("HISTORY_QUALITY_FAILED", "Invalid full-step modal coordinates")
    initial_q = np.asarray(settings.initial_coordinates or (0.0,) * n)
    velocity = np.asarray(settings.initial_velocities or (0.0,) * n)
    if not np.array_equal(q[0], initial_q):
        raise BackendError("HISTORY_QUALITY_FAILED", "Initial coordinates differ")
    omega2 = np.asarray([m.eigenvalue_rad2_s2 for m in state.result.modes])
    damping = 2 * settings.damping * np.sqrt(omega2)
    forcing = -ground @ np.asarray([m.participation_xyz for m in state.result.modes]).T
    accel = forcing[0] - damping * velocity - omega2 * q[0]
    selected = sorted(set(range(0, len(times), settings.grid.output_stride)) | {len(times) - 1})
    sampled_accel = [accel.copy()]
    max_residual = 0.0
    selected_set = set(selected)
    for step in range(1, len(times)):
        check_cancel(cancelled)
        # Inverting consecutive displacement differences excites a neutral
        # alternating roundoff mode. Recover velocity from trapezoidal velocity
        # compatibility and equilibrium, then independently check the position
        # equation in acceleration units. The acceptance tolerance is unchanged.
        next_velocity = (velocity + dt / 2 * (
            accel + forcing[step] - omega2 * q[step])) / (1 + dt / 2 * damping)
        next_accel = forcing[step] - damping * next_velocity - omega2 * q[step]
        predicted_q = q[step - 1] + dt * velocity + dt * dt / 4 * accel
        residual = 4 / (dt * dt) * (q[step] - predicted_q) - next_accel
        scale = max(float(np.max(np.abs(forcing[step]))),
                    float(np.max(np.abs(omega2 * q[step]))), 1.0)
        max_residual = max(max_residual, float(np.max(np.abs(residual))) / scale)
        velocity, accel = next_velocity, next_accel
        if step in selected_set:
            sampled_accel.append(accel.copy())
    if not np.isfinite(max_residual) or max_residual > 1e-8:
        raise BackendError("HISTORY_QUALITY_FAILED", "Reconstructed modal equilibrium failed")
    eigen_residual = state.stiffness @ state.shapes - (state.mass @ state.shapes) * omega2[None, :]
    channels, recovery = responses(model, state.shapes, np.asarray(eigen_residual))
    values = q @ recovery.T
    relative = np.asarray(sampled_accel) @ state.shapes.T
    influence = np.asarray([[float(e.dof == d) for d in ("UX", "UY", "UZ")]
                            for e in model.dof_map.entries])
    expected = dict(
        times=times[selected], signed_responses=values[selected], relative_accelerations=relative,
        absolute_accelerations=relative + ground[selected] @ influence.T,
        minima=values.min(axis=0), maxima=values.max(axis=0),
    )
    if result["steps"] != selected or result["channels"] != [c.model_dump() for c in channels]:
        raise BackendError("HISTORY_QUALITY_FAILED", "Sample/channel identity differs")
    for field, wanted in expected.items():
        actual = np.asarray(result[field])
        if actual.shape != wanted.shape or not np.isfinite(actual).all() or not np.allclose(
            actual, wanted, rtol=1e-8, atol=1e-10,
        ):
            raise BackendError("HISTORY_QUALITY_FAILED", f"Recovered {field} differs")
    for prefix, indices in (("minimum", values.argmin(axis=0)), ("maximum", values.argmax(axis=0))):
        if (result[f"{prefix}_internal_steps"] != indices.tolist()
                or result[f"{prefix}_internal_times"] != times[indices].tolist()):
            raise BackendError("HISTORY_QUALITY_FAILED", "Internal-step extrema identity differs")
    return dict(version="native-history-quality/1", status="passed", max_residual=max_residual)
