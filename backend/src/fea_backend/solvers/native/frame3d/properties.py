"""Physical dimensions stay intact; only work-conjugate elastic rigidities change."""

from fea_backend.domain.compilation import CompiledElement
from fea_backend.domain.models import Frame3DSection, FrameStiffnessModifiers, Material


def effective(
    element: CompiledElement, material: Material
) -> tuple[float, float, float, float, float | None, float | None]:
    section = element.section
    assert isinstance(section, Frame3DSection) and material.nu is not None
    G = material.G or material.E / (2 * (1 + material.nu))
    m = element.stiffness_modifiers
    assert m is None or isinstance(m, FrameStiffnessModifiers)
    EA = material.E * section.A * (m.axial if m else 1)
    EIy = material.E * section.Iy * (m.bending_y if m else 1)
    EIz = material.E * section.Iz * (m.bending_z if m else 1)
    GJ = G * section.J * (m.torsion if m else 1)
    if element.formulation != "timoshenko":
        return EA, EIy, EIz, GJ, None, None
    assert section.Ay is not None and section.Az is not None
    return (
        EA,
        EIy,
        EIz,
        GJ,
        G * section.Ay * (m.shear_y if m else 1),
        G * section.Az * (m.shear_z if m else 1),
    )
