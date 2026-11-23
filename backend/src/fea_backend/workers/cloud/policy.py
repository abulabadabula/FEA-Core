"""Fixed free static profiles; an environment flag never replaces DB admission."""

from typing import TYPE_CHECKING

from fea_backend.errors import BackendError

if TYPE_CHECKING:
    from fea_backend.config import Settings

LEGACY_PROFILE = "native2d-free-v1"
FREE_PROFILE = "native-static-free-v2"
STATIC_ENGINES = ("native-2d", "native-3d", "native-shell-3d", "native-connected-3d")
MAX_NODES = 1000
MAX_ELEMENTS = 2000
MAX_DOFS = 6000


def profile_engines(profile: str) -> tuple[str, ...]:
    return (
        ("native-2d",)
        if profile == LEGACY_PROFILE
        else STATIC_ENGINES
        if profile == FREE_PROFILE
        else ()
    )


def profile_dofs(profile: str) -> int:
    return 300 if profile == LEGACY_PROFILE else MAX_DOFS if profile == FREE_PROFILE else 0


def bounded_model(model: "CanonicalModel") -> None:
    if len(model.nodes) > MAX_NODES or len(model.elements) > MAX_ELEMENTS:
        raise BackendError(
            "CLOUD_MODEL_LIMIT",
            "Free static model: at most 1000 nodes and 2000 elements, including generated mesh",
        )


def bounded_request(model: "CanonicalModel", request: "PlanInput") -> "PlanInput":
    """Clamp effective limits before freezing; never silently omit loads or outputs."""
    from fea_backend.domain.planning import SolverOption

    bounded_model(model)
    if request.analysis.kind != "linear_static" or len(request.analysis.case_ids) != 1:
        raise BackendError(
            "CLOUD_PLAN_UNSUPPORTED", "Free cloud accepts one linear-static load case per job"
        )
    settings = request.settings
    post = settings.postprocessing
    if post is not None and (post.combinations or post.envelopes):
        raise BackendError(
            "CLOUD_PLAN_UNSUPPORTED",
            "Derived result batches are unavailable in the free cloud profile",
        )
    options = settings.solver_options
    if model.dimension == 3:
        stations = next((option.value for option in options if option.name == "member_stations"), 3)
        if not isinstance(stations, int) or isinstance(stations, bool) or not 2 <= stations <= 3:
            raise BackendError(
                "CLOUD_PLAN_UNSUPPORTED", "Free spatial member recovery uses 2 or 3 stations"
            )
        if not any(option.name == "member_stations" for option in options):
            options = (*options, SolverOption(name="member_stations", value=3))
    return request.model_copy(
        update={
            "settings": settings.model_copy(
                update={
                    "max_dofs": min(settings.max_dofs, 300 if model.dimension == 2 else MAX_DOFS),
                    "solver_options": options,
                    "postprocessing": post.model_copy(
                        update={"max_field_rows": min(post.max_field_rows, 20_000)}
                    )
                    if post
                    else post,
                }
            )
        }
    )


def require_cloud_execution(settings: "Settings | None" = None) -> None:
    if (
        getattr(settings, "execution_mode", None) != "vercel"
        or getattr(settings, "profile", None) != "cloud"
        or getattr(settings, "cloud_analysis_enabled", False) is not True
        or not profile_engines(getattr(settings, "cloud_compute_profile", ""))
        or getattr(settings, "solver_allowlist", ())
        != profile_engines(getattr(settings, "cloud_compute_profile", ""))
    ):
        raise BackendError(
            "CLOUD_ANALYSIS_PAUSED", "The reviewed free cloud profile is not enabled"
        )


if TYPE_CHECKING:
    from fea_backend.domain.contracts import PlanInput
    from fea_backend.domain.models import CanonicalModel
