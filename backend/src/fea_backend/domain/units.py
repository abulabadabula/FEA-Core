"""Explicit dimensional boundary conversion. No heuristic unit inference."""

import math

from fea_backend.errors import BackendError

# quantity -> unit -> scale to SI
SCALES: dict[str, dict[str, float]] = {
    "stress": {"Pa": 1, "kN/m2": 1e3, "MPa": 1e6},
    "length": {"m": 1, "mm": 1e-3},
    "area": {"m2": 1, "mm2": 1e-6},
    "inertia": {"m4": 1, "mm4": 1e-12},
    "force": {"N": 1, "kN": 1e3},
    "moment": {"N*m": 1, "kN*m": 1e3},
    "line_force": {"N/m": 1, "kN/m": 1e3},
    "body_force": {"N/m3": 1, "kN/m3": 1e3},
    "traction": {"N/m2": 1, "kN/m2": 1e3},
    "angle": {"rad": 1, "deg": math.pi / 180},
    "density": {"kg/m3": 1},
    "acceleration": {"m/s2": 1},
}


def convert(value: float, quantity: str, source: str, target: str) -> float:
    try:
        factor = SCALES[quantity][source] / SCALES[quantity][target]
    except KeyError as exc:
        raise BackendError("UNIT_PROFILE_REQUIRED", "Unknown or incompatible unit") from exc
    if isinstance(value, bool) or not math.isfinite(value):
        raise BackendError("NONFINITE_VALUE", "Finite numeric value required")
    result = value * factor
    if not math.isfinite(result):
        raise BackendError("NONFINITE_VALUE", "Unit conversion overflow")
    return result
