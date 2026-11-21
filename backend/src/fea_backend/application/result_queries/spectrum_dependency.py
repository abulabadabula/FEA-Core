"""Cheap metadata admission; no FE assembly/eigen/spectrum solve in HTTP."""

from fea_backend.domain.modal import ModalContext
from fea_backend.domain.spectrum_dependency import SpectrumDependencyQuery
from fea_backend.errors import BackendError


def review_settings(context: ModalContext, query: SpectrumDependencyQuery) -> tuple[str, ...]:
    settings, summary = query.settings, context.provenance.summary
    mass = {row.direction: row.accessible_ratio for row in summary.direction_mass}
    warnings = []
    for excitation in settings.excitations:
        ratio = mass[excitation.direction]
        if ratio is None:
            raise BackendError("SPECTRUM_NO_ACCESSIBLE_MASS", "No accessible dynamic mass")
        if ratio < settings.minimum_mass_ratio:
            if settings.insufficient_mass == "reject":
                raise BackendError(
                    "SPECTRUM_MASS_COVERAGE", "Insufficient captured/accessible mass"
                )
            warnings.append(f"{excitation.direction}: insufficient captured/accessible mass")
        points = excitation.function.points
        if excitation.extrapolation == "reject" and any(
            not points[0][0] <= mode.period_s <= points[-1][0] for mode in summary.modes
        ):
            raise BackendError("SPECTRUM_PERIOD_RANGE", "Modal period outside explicit spectrum")
        if settings.modal_combination == "SRSS" or excitation.function.damping == 0:
            frequencies = sorted(m.frequency_hz for m in summary.modes)
            if any(1 - a / b < 1e-8 for a, b in zip(frequencies, frequencies[1:], strict=False)):
                raise BackendError(
                    "SPECTRUM_REPEATED_ZERO_DAMPING", "Repeated modes need positive-damping CQC"
                )
    return tuple(warnings)
