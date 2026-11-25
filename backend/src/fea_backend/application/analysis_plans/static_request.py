"""Server-owned defaults for the interactive 2D/3D linear-static workflow."""

from fea_backend.domain.compilation import PrescribedDisplacement
from fea_backend.domain.contracts import PlanInput, SolverCapabilities
from fea_backend.domain.models import CanonicalModel
from fea_backend.errors import BackendError


def static_request(
    model: CanonicalModel,
    capabilities: tuple[SolverCapabilities, ...],
    case_id: str,
    engine: str,
    prescribed: tuple[PrescribedDisplacement, ...],
) -> PlanInput:
    frames = [e for e in model.elements if e.kind in ("frame2d", "frame3d", "truss2d")]
    surfaces = [e for e in model.elements if e.kind == "surface"]
    spatial = model.dimension == 3 and bool(
        model.constraints
        or model.building
        or any(
            e.kind == "frame3d"
            and (e.formulation == "timoshenko" or e.end_geometry or e.stiffness_modifiers)
            for e in model.elements
        )
        or any(
            e.stiffness_modifiers or e.formulation in ("Membrane", "Plate-Thin", "Shell-Thin")
            for e in surfaces
        )
    )
    constraint_policy = (
        "spatial_rigid_3d"
        if spatial
        else (
            {
                "Equal": "equal_2d",
                "Body": "body_rigid_2d",
                "Diaphragm": "diaphragm_xy_2d",
            }.get(model.constraints[0].kind, "reject")
            if model.constraints
            else "reject"
        )
    )
    outputs = ["nodal_translation", "support_force"]
    if frames or any(
        e.formulation in ("Plate-Thin", "Shell-Thin", "Shell-Thick") for e in surfaces
    ):
        outputs += ["nodal_rotation", "support_moment"]
    if frames:
        outputs += ["member_force", "member_displacement"]
    if spatial:
        outputs += ["constraint_force", "constraint_moment"]
    if model.building:
        outputs += [
            "story_translation",
            "story_rotation",
            "story_drift",
            "story_drift_ratio",
            "story_max_drift_ratio",
            "story_force",
            "story_moment",
        ]
        if model.building.piers:
            outputs += ["pier_force", "pier_moment"]
    if surfaces and model.dimension == 2:
        outputs += ["plane_stress", "plane_strain"]
    if surfaces and model.dimension == 3:
        outputs += ["shell_surface_stress"]
        if any(e.formulation in ("Membrane", "Shell-Thin", "Shell-Thick") for e in surfaces):
            outputs += ["shell_membrane_force"]
        if any(e.formulation in ("Plate-Thin", "Shell-Thin", "Shell-Thick") for e in surfaces):
            outputs += ["shell_bending_moment", "shell_shear_force"]
    native = [c for c in capabilities if c.engine.startswith("native-")]
    selected = next(
        (c for c in native if f"{c.engine}@{c.engine_version}/{c.adapter_version}" == engine), None
    )
    if not native or engine and selected is None:
        raise BackendError(
            "SELECTED_NATIVE_ENGINE_UNAVAILABLE", "No requested native engine is installed"
        )
    return PlanInput.model_validate(
        {
            "analysis": {
                "kind": "linear_static",
                "case_ids": [case_id],
                "output_fields": outputs,
                "wall_time_seconds": 120,
                "memory_mib": 512,
            },
            "solver": {
                "mode": "explicit",
                "engine": selected.engine,
                "engine_version": selected.engine_version,
                "adapter_version": selected.adapter_version,
            }
            if selected
            else {"mode": "auto", "allowed_engines": [c.engine for c in native]},
            "settings": {
                "compiler": {
                    "shell_policy": "planar_surface_cartesian"
                    if surfaces and model.dimension == 3
                    else "reject",
                    "constraint_policy": constraint_policy,
                    "prescribed_displacements": [d.model_dump(mode="json") for d in prescribed],
                }
            },
        }
    )
