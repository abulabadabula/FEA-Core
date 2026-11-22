"""Only the reviewed free native-2d profile may reach queue/VM allocation."""

from typing import TYPE_CHECKING

from fea_backend.errors import BackendError

if TYPE_CHECKING:
    from fea_backend.config import Settings

FREE_PROFILE = "native2d-free-v1"


def require_cloud_execution(settings: "Settings | None" = None) -> None:
    if (
        getattr(settings, "execution_mode", None) != "vercel"
        or getattr(settings, "profile", None) != "cloud"
        or getattr(settings, "cloud_analysis_enabled", False) is not True
        or getattr(settings, "cloud_compute_profile", None) != FREE_PROFILE
        or getattr(settings, "solver_allowlist", ()) != ("native-2d",)
    ):
        raise BackendError(
            "CLOUD_ANALYSIS_PAUSED", "The reviewed free cloud profile is not enabled"
        )
