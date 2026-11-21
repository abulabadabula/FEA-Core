"""Pseudo-acceleration spectra; signed modal responses precede scalar SRSS/CQC."""

from typing import Any

import numpy as np

from fea_backend.domain.advanced3d import (
    MassDefinition,
    ModalSettings,
    ResponseChannel,
    SpectrumDirectionResult,
    SpectrumResult,
    SpectrumSettings,
)
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import check_cancel, dependency, source_hash
from fea_backend.solvers.native.advanced3d.modal import ModalState
from fea_backend.solvers.native.advanced3d.responses import responses
from fea_backend.solvers.native.elements import Array


def correlation(omega: Array, damping: float, method: str) -> Array:
    """Equal-damping Wilson/Der Kiureghian/Bayo CQC, ratio <= 1 for stability."""
    if (
        omega.ndim != 1
        or not len(omega)
        or not np.isfinite(omega).all()
        or np.any(omega <= 0)
        or not np.isfinite(damping)
        or not 0 <= damping < 1
        or method not in {"SRSS", "CQC"}
    ):
        raise BackendError("SPECTRUM_PARAMETERS", "Invalid frequency/damping/combination")
    ratio = np.minimum(omega[:, None], omega[None, :]) / np.maximum(omega[:, None], omega[None, :])
    near = (1 - ratio < 1e-8) & ~np.eye(len(omega), dtype=bool)
    if np.any(near) and (method == "SRSS" or damping == 0):
        raise BackendError(
            "SPECTRUM_REPEATED_ZERO_DAMPING", "Repeated modes require positive-damping CQC"
        )
    if method == "SRSS" or damping == 0:
        return np.eye(len(omega))
    # Algebraically equal to 8*zeta²*(1+r)*r^(3/2) /
    # ((1-r²)² + 4*zeta²*r*(1+r)²).
    # Divide numerator and denominator by zeta² to avoid underflow for small zeta.
    with np.errstate(over="ignore"):
        denominator = ((1 - ratio**2) / damping) ** 2 + 4 * ratio * (1 + ratio) ** 2
    result = 8 * (1 + ratio) * ratio**1.5 / denominator
    np.fill_diagonal(result, 1.0)
    return np.asarray(result)


def quadratic_peaks(signed: Array, rho: Array) -> Array:
    if (
        signed.ndim != 2
        or not all(signed.shape)
        or rho.shape != (signed.shape[1], signed.shape[1])
        or not np.isfinite(signed).all()
        or not np.isfinite(rho).all()
    ):
        raise BackendError("SPECTRUM_RESPONSE_INVALID", "Invalid signed modal response matrix")
    # Scale each response separately to avoid overflow/underflow of squared units.
    scale = np.max(np.abs(signed), axis=1)
    normalized = np.divide(
        signed, scale[:, None], out=np.zeros_like(signed), where=scale[:, None] != 0
    )
    squared = np.einsum("ij,jk,ik->i", normalized, rho, normalized)
    if np.any(squared < -1e-10):
        raise BackendError("SPECTRUM_CORRELATION_INVALID", "Negative quadratic response")
    result = np.sqrt(np.maximum(squared, 0)) * scale
    if not np.isfinite(result).all():
        raise BackendError("NONFINITE_RESULT", "Nonfinite spectral response")
    return np.asarray(result)


def solve_spectrum(
    model: AnalysisModel,
    modal: ModalState,
    mass: MassDefinition,
    modal_settings: ModalSettings,
    settings: SpectrumSettings,
    *,
    cancelled: Any = None,
) -> SpectrumResult:
    if (
        modal.result.dependency_hash != dependency(model, mass, modal_settings)
        or modal.result.runtime_source_hash != source_hash()
    ):
        raise BackendError(
            "MODAL_DEPENDENCY_MISMATCH", "Spectrum and modal frozen dependencies differ"
        )
    modes = modal.result.modes
    omega = np.sqrt([m.eigenvalue_rad2_s2 for m in modes])
    periods = np.asarray([m.period_s for m in modes])
    directions = []
    warnings = []
    channels: tuple[ResponseChannel, ...] = ()
    for excitation in settings.excitations:
        check_cancel(cancelled)
        d = ("UX", "UY", "UZ").index(excitation.direction)
        coverage = modal.result.direction_mass[d].accessible_ratio
        if coverage is None:
            raise BackendError(
                "SPECTRUM_NO_ACCESSIBLE_MASS", "Excitation has no accessible dynamic mass"
            )
        if coverage < settings.minimum_mass_ratio:
            message = (
                f"{excitation.direction}: accessible modal mass ratio "
                f"{coverage:.6g} < {settings.minimum_mass_ratio}"
            )
            if settings.insufficient_mass == "reject":
                raise BackendError("SPECTRUM_MASS_COVERAGE", message)
            warnings.append(message)
        points = np.asarray(excitation.function.points)
        if excitation.extrapolation == "reject" and (
            np.min(periods) < points[0, 0] or np.max(periods) > points[-1, 0]
        ):
            raise BackendError("SPECTRUM_PERIOD_RANGE", "Modal period outside explicit spectrum")
        acceleration = np.interp(periods, points[:, 0], points[:, 1]) * excitation.scale_m_s2
        gamma = np.asarray([m.participation_xyz[d] for m in modes])
        coefficients = gamma * acceleration / omega**2
        displacement = modal.shapes * coefficients[None, :]
        equivalent = np.asarray(modal.mass @ modal.shapes) * (gamma * acceleration)[None, :]
        residual = np.asarray(modal.stiffness @ displacement - equivalent)
        channels, signed = responses(model, displacement, residual)
        rho = correlation(omega, excitation.function.damping, settings.modal_combination)
        peaks = quadratic_peaks(signed, rho)
        directions.append(
            SpectrumDirectionResult(
                direction=excitation.direction,
                spectral_accelerations_m_s2=tuple(acceleration),
                peaks=tuple(peaks),
                mass_ratio=coverage,
            )
        )
    per_direction = np.asarray([d.peaks for d in directions]).T
    combined = (
        quadratic_peaks(per_direction, np.eye(len(directions)))
        if settings.direction_combination == "SRSS"
        else per_direction.sum(axis=1)
    )
    return SpectrumResult(
        id=settings.id,
        dependency_hash=dependency(model, settings, modal.result.dependency_hash),
        modal_dependency_hash=modal.result.dependency_hash,
        settings=settings,
        channels=channels,
        peaks=tuple(combined),
        directions=tuple(directions),
        warnings=tuple(warnings),
    )
