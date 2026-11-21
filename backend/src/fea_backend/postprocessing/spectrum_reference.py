"""Independent scalar spectrum reference; no production spectrum imports.

For equal positive damping, solve the cross-oscillator stationary covariance
equations A_i C + C A_j.T + b b.T = 0. They give Cxx=2*z /
((wi+wj)*((wi-wj)**2+4*z*z*wi*wj)) and Cxx(i,i)=1/(4*z*wi**3).
Normalize these covariances rather than evaluate the production ratio formula.
Decimal arithmetic prevents tiny damping or close roots from underflowing the
covariance equations. Zero damping has only the separated-mode limiting rule.
"""

import bisect
from decimal import Decimal, localcontext
from typing import Any

import numpy as np

from fea_backend.domain.advanced3d import SpectrumExcitation
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import check_cancel
from fea_backend.solvers.native.elements import Array


def reference_accelerations(excitation: SpectrumExcitation, periods: Array) -> Array:
    points = excitation.function.points
    times = [p[0] for p in points]
    values = []
    with localcontext() as ctx:
        ctx.prec = 80
        scale = Decimal.from_float(excitation.scale_m_s2)
        for period in periods:
            t = float(period)
            if excitation.extrapolation == "reject" and not times[0] <= t <= times[-1]:
                raise BackendError(
                    "SPECTRUM_PERIOD_RANGE", "Modal period outside explicit spectrum"
                )
            i = bisect.bisect_right(times, t)
            if i == 0:
                ordinate = Decimal.from_float(points[0][1])
            elif i == len(times):
                ordinate = Decimal.from_float(points[-1][1])
            else:
                a, b = (Decimal.from_float(x) for x in (times[i - 1], times[i]))
                ya, yb = (Decimal.from_float(p[1]) for p in points[i - 1 : i + 1])
                fraction = (Decimal.from_float(t) - a) / (b - a)
                ordinate = (1 - fraction) * ya + fraction * yb
            values.append(float(ordinate * scale))
    result = np.asarray(values)
    if not np.isfinite(result).all() or np.any(result < 0):
        raise BackendError("SPECTRUM_QUALITY_NUMERICS", "Unresolved spectrum acceleration")
    return result


def reference_correlation(
    omega: Array, damping: float, method: str, *, cancelled: Any = None
) -> Array:
    if (
        omega.ndim != 1
        or not 1 <= len(omega) <= 256
        or not np.isfinite(omega).all()
        or np.any(omega <= 0)
        or not np.isfinite(damping)
        or not 0 <= damping < 1
        or method not in {"SRSS", "CQC"}
    ):
        raise BackendError("SPECTRUM_PARAMETERS", "Invalid reference frequencies or combination")
    result = np.eye(len(omega))
    with localcontext() as ctx:
        ctx.prec = 80
        z = Decimal.from_float(damping)
        frequencies = [Decimal.from_float(float(w)) for w in omega]
        for i, wi in enumerate(frequencies):
            check_cancel(cancelled)
            for j in range(i):
                wj = frequencies[j]
                near = 1 - min(wi, wj) / max(wi, wj) < Decimal("1e-8")
                if near and (method == "SRSS" or damping == 0):
                    raise BackendError(
                        "SPECTRUM_REPEATED_ZERO_DAMPING", "Repeated modes need positive-damping CQC"
                    )
                if method == "SRSS" or damping == 0:
                    continue
                cross = 2 * z / ((wi + wj) * ((wi - wj) ** 2 + 4 * z * z * wi * wj))
                variance_i = 1 / (4 * z * wi**3)
                variance_j = 1 / (4 * z * wj**3)
                value = float(cross / (variance_i * variance_j).sqrt())
                if not np.isfinite(value) or not 0 <= value <= 1:
                    raise BackendError("SPECTRUM_QUALITY_NUMERICS", "Invalid reference covariance")
                result[i, j] = result[j, i] = value
    return result


def reference_peaks(signed: Array, rho: Array, *, cancelled: Any = None) -> Array:
    """Bounded row batches; independent matrix-product reduction, not solver einsum."""
    result = np.empty(signed.shape[0])
    for start in range(0, len(result), 256):
        check_cancel(cancelled)
        block = signed[start : start + 256]
        scale = np.max(np.abs(block), axis=1)
        normalized = np.divide(
            block, scale[:, None], out=np.zeros_like(block), where=scale[:, None] != 0
        )
        squared = np.sum((normalized @ rho) * normalized, axis=1)
        if not np.isfinite(squared).all() or np.any(squared < -1e-10):
            raise BackendError("SPECTRUM_QUALITY_NUMERICS", "Unresolved reference quadratic peaks")
        result[start : start + len(block)] = np.sqrt(np.maximum(squared, 0)) * scale
    if not np.isfinite(result).all():
        raise BackendError("SPECTRUM_QUALITY_NUMERICS", "Nonfinite reference peaks")
    return result
