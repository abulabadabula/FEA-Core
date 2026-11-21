"""Fail-closed numerical spectrum verification and frozen modal dependencies.

Shared physical assembly and signed response recovery are intentional. Spectrum
interpolation, participation, covariance and peak reduction are independently
evaluated; analytical tests separately qualify support and story recovery.
No plan, job, authorization, static quality or publication is implied here.
"""

from typing import Any

import numpy as np
from pydantic import ValidationError

from fea_backend.domain.advanced3d import ResponseChannel, SpectrumSettings
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.modal import FrozenModalInput, ModalQualityReport, ModalRawResult
from fea_backend.domain.spectrum import FrozenSpectrumInput, SpectrumRawResult
from fea_backend.domain.spectrum_quality import SpectrumQualityMetric, SpectrumQualityReport
from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal import verify_modal_result
from fea_backend.postprocessing.modal_inputs import contract_hash
from fea_backend.postprocessing.spectrum_reference import (
    reference_accelerations,
    reference_correlation,
    reference_peaks,
)
from fea_backend.solvers.native.advanced3d.common import check_cancel, dependency, source_hash
from fea_backend.solvers.native.advanced3d.mass import assemble_mass
from fea_backend.solvers.native.advanced3d.responses import responses
from fea_backend.solvers.native.elements import Array
from fea_backend.solvers.native.shell.kernel import assemble


def freeze_spectrum_inputs(
    model: AnalysisModel,
    modal: FrozenModalInput,
    modal_raw: ModalRawResult,
    settings: SpectrumSettings,
    *,
    cancelled: Any = None,
) -> FrozenSpectrumInput:
    """No eigen solve; revalidate the complete raw modal dependency before freezing."""
    frozen, _ = checked_spectrum_dependency(model, modal, modal_raw, settings, cancelled=cancelled)
    return frozen


def checked_spectrum_dependency(
    model: AnalysisModel,
    modal: FrozenModalInput,
    modal_raw: ModalRawResult,
    settings: SpectrumSettings,
    *,
    cancelled: Any = None,
) -> tuple[FrozenSpectrumInput, ModalQualityReport]:
    check_cancel(cancelled)
    try:
        modal = FrozenModalInput.model_validate(modal.model_dump(mode="json"))
        modal_raw = ModalRawResult.model_validate(modal_raw.model_dump(mode="json"))
        settings = SpectrumSettings.model_validate(settings.model_dump(mode="json"))
    except ValidationError as exc:
        raise BackendError("SPECTRUM_INPUT_INVALID", "Invalid spectrum/modal dependency") from exc
    report = verify_modal_result(model, modal, modal_raw, cancelled=cancelled)
    if report.status != "passed":
        raise BackendError("SPECTRUM_MODAL_QUALITY_FAILED", "Modal dependency failed verification")
    periods = np.asarray([m.period_s for m in modal_raw.result.modes])
    omega = np.sqrt([m.eigenvalue_rad2_s2 for m in modal_raw.result.modes])
    mass = {m.direction: m.accessible_ratio for m in modal_raw.result.direction_mass}
    for excitation in settings.excitations:
        check_cancel(cancelled)
        ratio = mass[excitation.direction]
        if ratio is None:
            raise BackendError("SPECTRUM_NO_ACCESSIBLE_MASS", "No accessible dynamic mass")
        if ratio < settings.minimum_mass_ratio and settings.insufficient_mass == "reject":
            raise BackendError("SPECTRUM_MASS_COVERAGE", "Insufficient captured/accessible mass")
        reference_accelerations(excitation, periods)
        reference_correlation(
            omega, excitation.function.damping, settings.modal_combination, cancelled=cancelled
        )
    frozen = FrozenSpectrumInput(
        modal=modal, modal_raw_hash=contract_hash(modal_raw), settings=settings
    )
    check_cancel(cancelled)
    if source_hash() != modal.runtime_source_hash:
        raise BackendError("SPECTRUM_SOURCE_CHANGED", "Source changed while binding spectrum")
    return frozen, report


def verify_spectrum_result(
    model: AnalysisModel,
    frozen: FrozenSpectrumInput,
    modal_raw: ModalRawResult,
    raw: SpectrumRawResult,
    *,
    cancelled: Any = None,
) -> SpectrumQualityReport:
    try:
        frozen = FrozenSpectrumInput.model_validate(frozen.model_dump(mode="json"))
        raw = SpectrumRawResult.model_validate(raw.model_dump(mode="json"))
    except ValidationError as exc:
        raise BackendError("SPECTRUM_QUALITY_INVALID_RAW", "Invalid spectrum input/output") from exc
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            actual, modal_quality = checked_spectrum_dependency(
                model, frozen.modal, modal_raw, frozen.settings, cancelled=cancelled
            )
            if actual != frozen:
                raise BackendError(
                    "SPECTRUM_QUALITY_BINDING", "Frozen modal raw dependency changed"
                )
            return _verify(model, frozen, modal_raw, modal_quality, raw, cancelled)
    except (np.linalg.LinAlgError, FloatingPointError, OverflowError) as exc:
        raise BackendError("SPECTRUM_QUALITY_NUMERICS", "Unresolved spectrum verification") from exc


def _verify(
    model: AnalysisModel,
    frozen: FrozenSpectrumInput,
    modal_raw: ModalRawResult,
    modal_quality: ModalQualityReport,
    raw: SpectrumRawResult,
    cancelled: Any,
) -> SpectrumQualityReport:
    result, settings = raw.result, frozen.settings
    if (
        raw.input_hash != contract_hash(frozen)
        or raw.modal_raw_hash != frozen.modal_raw_hash
        or result.settings != settings
        or result.modal_dependency_hash != modal_raw.result.dependency_hash
        or result.dependency_hash != dependency(model, settings, modal_raw.result.dependency_hash)
        or result.formula != frozen.formula_version
    ):
        raise BackendError("SPECTRUM_QUALITY_BINDING", "Spectrum raw/frozen dependency differs")
    check_cancel(cancelled)
    modes = modal_raw.result.modes
    shapes = np.asarray([m.shape for m in modes]).T
    eigenvalues = np.asarray([m.eigenvalue_rad2_s2 for m in modes])
    periods = np.asarray([m.period_s for m in modes])
    omega = np.sqrt(eigenvalues)
    K, _, _, _, _ = assemble(model, None, False)
    M = assemble_mass(model, frozen.modal.analysis.mass).matrix
    mass_shapes = np.asarray(M @ shapes)
    influence = np.array(
        [[float(e.dof == d) for d in ("UX", "UY", "UZ")] for e in model.dof_map.entries]
    )
    generalized_mass = np.sum(shapes * mass_shapes, axis=0)
    participation = (shapes.T @ M @ influence) / generalized_mass[:, None]
    metrics: list[SpectrumQualityMetric] = []

    def metric(name: str, error: float, direction: Any = None, limit: float = 1e-8) -> None:
        if not np.isfinite(error):
            raise BackendError("SPECTRUM_QUALITY_NUMERICS", "Nonfinite spectrum quality metric")
        metrics.append(
            SpectrumQualityMetric(name=name, error=error, limit=limit, direction=direction)
        )

    def relative(a: Array, b: Array) -> float:
        return float(
            np.max(np.abs(a - b), initial=0)
            / max(float(np.max(np.abs(a), initial=0)), float(np.max(np.abs(b), initial=0)), 1e-300)
        )

    def peak_metrics(
        a: Array, b: Array, channels: tuple[ResponseChannel, ...], direction: Any = None
    ) -> None:
        # Compare each physical field/unit separately; a large moment must not
        # hide an erroneous displacement. These are relative infinity norms.
        for field, unit in sorted({(c.field, c.unit) for c in channels}):
            indices = [i for i, c in enumerate(channels) if (c.field, c.unit) == (field, unit)]
            metric(f"peaks:{field}:{unit}", relative(a[indices], b[indices]), direction)

    expected_directions = []
    expected_warnings = []
    channels: tuple[ResponseChannel, ...] = ()
    for excitation, row in zip(settings.excitations, result.directions, strict=True):
        check_cancel(cancelled)
        direction = excitation.direction
        d = ("UX", "UY", "UZ").index(direction)
        coverage = modal_raw.result.direction_mass[d].accessible_ratio
        assert coverage is not None  # checked_spectrum_dependency refused inaccessible directions
        if coverage < settings.minimum_mass_ratio:
            expected_warnings.append(
                f"{direction}: accessible modal mass ratio {coverage:.6g} "
                f"< {settings.minimum_mass_ratio}"
            )
        acceleration = reference_accelerations(excitation, periods)
        if len(row.spectral_accelerations_m_s2) != len(modes):
            raise BackendError("SPECTRUM_QUALITY_DIMENSIONS", "Spectrum acceleration count differs")
        metric(
            "pseudo_acceleration_scale",
            relative(np.asarray(row.spectral_accelerations_m_s2), acceleration),
            direction,
            1e-12,
        )
        metric("mass_coverage", abs(row.mass_ratio - coverage), direction, 1e-12)
        factors = participation[:, d] * acceleration
        displacement = shapes * (factors / eigenvalues)[None, :]
        residual = np.asarray(K @ displacement) - mass_shapes * factors[None, :]
        channels, signed = responses(model, displacement, residual)
        if channels != result.channels:
            raise BackendError("SPECTRUM_QUALITY_CHANNELS", "Spectrum response identities differ")
        rho = reference_correlation(
            omega, excitation.function.damping, settings.modal_combination, cancelled=cancelled
        )
        expected = reference_peaks(signed, rho, cancelled=cancelled)
        peak_metrics(np.asarray(row.peaks), expected, channels, direction)
        expected_directions.append(expected)
    if tuple(expected_warnings) != result.warnings:
        raise BackendError("SPECTRUM_QUALITY_COVERAGE", "Spectrum coverage diagnostics differ")
    blocks = np.asarray(expected_directions).T
    combined = (
        np.hypot.reduce(blocks, axis=1)
        if settings.direction_combination == "SRSS"
        else np.sum(blocks, axis=1)
    )
    peak_metrics(np.asarray(result.peaks), combined, channels)
    check_cancel(cancelled)
    if source_hash() != frozen.modal.runtime_source_hash:
        raise BackendError("SPECTRUM_SOURCE_CHANGED", "Source changed during spectrum verification")
    return SpectrumQualityReport(
        status="failed" if any(m.error > m.limit for m in metrics) else "passed",
        input_hash=contract_hash(frozen),
        raw_hash=contract_hash(raw),
        modal_raw_hash=frozen.modal_raw_hash,
        modal_quality_hash=contract_hash(modal_quality),
        runtime_source_hash=frozen.modal.runtime_source_hash,
        metrics=tuple(metrics),
    )
