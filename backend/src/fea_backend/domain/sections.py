"""Versioned closed-form properties for circular sections only. Inputs/outputs SI."""

import math
from dataclasses import dataclass

from fea_backend.domain.models import Material
from fea_backend.errors import BackendError

CALCULATOR_VERSION = "circular-sections/1"


def shear_modulus(material: Material) -> float:
    if material.G is not None:
        return material.G
    if material.nu is None:
        raise BackendError("MATERIAL_PROPERTY_MISSING", "Poisson ratio required to derive G")
    return material.E / (2 * (1 + material.nu))


@dataclass(frozen=True)
class CircularProperties:
    A: float
    Iy: float
    Iz: float
    J: float


def circular_properties(
    outer_diameter: float, thickness: float | None = None
) -> CircularProperties:
    if not math.isfinite(outer_diameter) or outer_diameter <= 0:
        raise BackendError("SECTION_GEOMETRY_INVALID", "Positive finite diameter required")
    inner = 0.0
    if thickness is not None:
        if not math.isfinite(thickness) or not 0 < thickness < outer_diameter / 2:
            raise BackendError("SECTION_GEOMETRY_INVALID", "Tube requires 0 < t < D/2")
        inner = outer_diameter - 2 * thickness
    area = math.pi * (outer_diameter**2 - inner**2) / 4
    inertia = math.pi * (outer_diameter**4 - inner**4) / 64
    return CircularProperties(area, inertia, inertia, 2 * inertia)
