"""Explicit formulation/channel validation; no guessed cracking or shear areas."""

from fea_backend.domain.models import CanonicalModel, Frame3D, Frame3DSection, Surface
from fea_backend.errors import BackendError


def validate_effective(model: CanonicalModel, policy: str) -> None:
    sections = {s.id: s for s in model.sections}
    for element in model.elements:
        modifiers = getattr(element, "stiffness_modifiers", None)
        shear_beam = isinstance(element, Frame3D) and element.formulation == "timoshenko"
        if modifiers is None and not shear_beam:
            continue
        if model.dimension != 3 or policy != "spatial_rigid_3d":
            raise BackendError(
                "UNSUPPORTED_FEATURE",
                "Effective stiffness/Timoshenko require native-connected-3d and spatial_rigid_3d",
            )
        if shear_beam:
            section = sections.get(element.section_id)
            if (
                not isinstance(section, Frame3DSection)
                or section.Ay is None
                or section.Az is None
                or section.shear_area_basis is None
            ):
                raise BackendError(
                    "TIMOSHENKO_SHEAR_AREAS_REQUIRED",
                    "Provide effective local Ay/Az (m²) including shear correction",
                )
        if modifiers is None:
            continue
        if not modifiers.basis.strip():
            raise BackendError(
                "STIFFNESS_BASIS_REQUIRED", "A nonblank effective stiffness assumption is required"
            )
        if isinstance(element, Frame3D) and element.formulation != "timoshenko":
            if modifiers.shear_y != 1 or modifiers.shear_z != 1:
                raise BackendError(
                    "INACTIVE_STIFFNESS_CHANNEL",
                    "EB has no independent transverse shear compliance",
                )
        if isinstance(element, Surface):
            membrane = (modifiers.membrane_x, modifiers.membrane_y, modifiers.membrane_xy)
            bending = (modifiers.bending_x, modifiers.bending_y, modifiers.bending_xy)
            shear = (modifiers.shear_xz, modifiers.shear_yz)
            absent = (
                (*bending, *shear)
                if element.formulation == "Membrane"
                else (*membrane, *shear)
                if element.formulation == "Plate-Thin"
                else shear
                if element.formulation == "Shell-Thin"
                else ()
            )
            if any(v != 1 for v in absent):
                raise BackendError(
                    "INACTIVE_STIFFNESS_CHANNEL",
                    "Modifier targets an absent surface strain channel",
                )
