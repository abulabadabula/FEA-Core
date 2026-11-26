"""Bounded interactive modal request, qualified for the source dimension."""

from fea_backend.domain.contracts import PlanInput, SolverCapabilities
from fea_backend.domain.modal import ModalInput
from fea_backend.domain.models import CanonicalModel
from fea_backend.errors import BackendError


def modal_request(
    model: CanonicalModel,
    capabilities: tuple[SolverCapabilities, ...],
    modal: ModalInput,
    engine: str = "",
) -> PlanInput:
    native = [
        c
        for c in capabilities
        if c.engine.startswith("native-")
        and any(r.analysis == "modal" and r.dimension == model.dimension for r in c.verified_rules)
    ]
    selected = next(
        (c for c in native if f"{c.engine}@{c.engine_version}/{c.adapter_version}" == engine), None
    )
    if not native or engine and selected is None:
        raise BackendError("ENGINE_UNAVAILABLE", "No qualified modal engine for this dimension")
    selection = dict(mode="auto", allowed_engines=[c.engine for c in native])
    if selected is not None:
        selection = dict(
            mode="explicit",
            engine=selected.engine,
            engine_version=selected.engine_version,
            adapter_version=selected.adapter_version,
        )
    return PlanInput.model_validate(
        dict(
            analysis=dict(
                kind="modal",
                case_ids=[modal.case_id],
                output_fields=["modal_summary", "modal_shape"],
                wall_time_seconds=30,
                memory_mib=512,
            ),
            solver=selection,
            settings=dict(
                modal=modal.model_dump(mode="json"),
                compiler=dict(
                    constraint_policy="spatial_rigid_3d" if model.dimension == 3 else "reject",
                    shell_policy="planar_surface_cartesian"
                    if model.dimension == 3 and any(e.kind == "surface" for e in model.elements)
                    else "reject",
                ),
            ),
        )
    )
