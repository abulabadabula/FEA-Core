"""Signed modal Newmark histories with internal-step extrema and explicit acceleration basis."""

from typing import Any

import numpy as np

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.inelastic3d import ModalHistorySettings
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import check_cancel, dependency
from fea_backend.solvers.native.advanced3d.modal import ModalState, solve_modal
from fea_backend.solvers.native.advanced3d.nonlinear import acceleration
from fea_backend.solvers.native.advanced3d.responses import responses


def modal_history(
    model: AnalysisModel, settings: ModalHistorySettings, *, cancelled: Any = None
) -> dict[str, Any]:
    modal = solve_modal(model, settings.mass, settings.modal, cancelled=cancelled)
    return integrate_modal_history(model, settings, modal, cancelled=cancelled)


def integrate_modal_history(
    model: AnalysisModel,
    settings: ModalHistorySettings,
    modal: ModalState,
    *,
    cancelled: Any = None,
) -> dict[str, Any]:
    """Internal integration entry; external raw dependencies require history_api verification."""
    check_cancel(cancelled)
    times, ground = acceleration(settings.grid)
    n = settings.modal.modes
    if (len(times) * n + 3 * len(times) * len(model.dof_map.entries)) > 2_000_000:
        raise BackendError("HISTORY_RESOURCE_LIMIT", "Time/DOF response budget exceeded")
    warnings = []
    for excitation in settings.grid.excitations:
        j = ("UX", "UY", "UZ").index(excitation.direction)
        coverage = modal.result.direction_mass[j].accessible_ratio
        if coverage is None:
            raise BackendError("HISTORY_NO_ACCESSIBLE_MASS", "Excitation has no accessible mass")
        if coverage + 1e-10 < settings.minimum_mass_ratio:
            message = f"{excitation.direction}: modal mass ratio {coverage:.6g}"
            if settings.insufficient_mass == "reject":
                raise BackendError("HISTORY_MASS_COVERAGE", message)
            warnings.append(message)
    omega2 = np.array([m.eigenvalue_rad2_s2 for m in modal.result.modes])
    damping = 2 * settings.damping * np.sqrt(omega2)
    gamma = np.array([m.participation_xyz for m in modal.result.modes])
    forcing = -ground @ gamma.T
    q, v, a = (np.zeros((len(times), n)) for _ in range(3))
    for initial, target in ((settings.initial_coordinates, q), (settings.initial_velocities, v)):
        if initial:
            if len(initial) != n:
                raise BackendError(
                    "HISTORY_INITIAL_DIMENSION", "Initial modal vector length differs"
                )
            target[0] = initial
    a[0] = forcing[0] - damping * v[0] - omega2 * q[0]
    dt = settings.grid.dt
    for i in range(1, len(times)):
        check_cancel(cancelled)
        predicted_q = q[i - 1] + dt * v[i - 1] + dt * dt / 4 * a[i - 1]
        predicted_v = v[i - 1] + dt / 2 * a[i - 1]
        a[i] = (forcing[i] - damping * predicted_v - omega2 * predicted_q) / (
            1 + dt / 2 * damping + dt * dt / 4 * omega2
        )
        q[i] = predicted_q + dt * dt / 4 * a[i]
        v[i] = predicted_v + dt / 2 * a[i]
    error = float(
        np.max(np.abs(a + damping * v + omega2 * q - forcing))
        / max(np.max(np.abs(forcing)), np.max(np.abs(omega2 * q)), 1.0)
    )
    if error > 1e-8:
        raise BackendError("HISTORY_RESIDUAL", "Modal dynamic equilibrium failed")
    # Modal restoring-load basis ensures truncation is not misreported as full-system balance.
    residual = modal.stiffness @ modal.shapes - (modal.mass @ modal.shapes) * omega2[None, :]
    channels, H = responses(model, modal.shapes, np.asarray(residual))
    if len(channels) * len(times) > 2_000_000:
        raise BackendError("HISTORY_RESOURCE_LIMIT", "Time/channel budget exceeded")
    values = q @ H.T
    selected = sorted(set(range(0, len(times), settings.grid.output_stride)) | {len(times) - 1})
    influence = np.array(
        [[float(e.dof == d) for d in ("UX", "UY", "UZ")] for e in model.dof_map.entries]
    )
    relative = a[selected] @ modal.shapes.T
    return dict(
        id=settings.id,
        analysis="linear_modal_time_history",
        integrator="newmark_average_acceleration/1",
        dependency_hash=dependency(model, settings),
        modal_dependency_hash=modal.result.dependency_hash,
        settings=settings.model_dump(mode="json"),
        modal=modal.result.model_dump(mode="json"),
        warnings=warnings,
        support_basis="retained_modal_restoring_force",
        max_residual=error,
        channels=[c.model_dump() for c in channels],
        steps=selected,
        times=times[selected].tolist(),
        signed_responses=values[selected].tolist(),
        relative_accelerations=relative.tolist(),
        absolute_accelerations=(relative + ground[selected] @ influence.T).tolist(),
        minima=values.min(axis=0).tolist(),
        maxima=values.max(axis=0).tolist(),
        minimum_internal_steps=values.argmin(axis=0).tolist(),
        maximum_internal_steps=values.argmax(axis=0).tolist(),
        minimum_internal_times=times[values.argmin(axis=0)].tolist(),
        maximum_internal_times=times[values.argmax(axis=0)].tolist(),
        modal_coordinates=q.tolist(),
    )
