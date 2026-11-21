"""Repository policy: never allocate metered cloud compute or queue messages.

Changing an environment variable does not override the user's local-only policy.
"""

from fea_backend.errors import BackendError


def require_cloud_execution() -> None:
    raise BackendError("CLOUD_ANALYSIS_PAUSED", "Cloud execution is disabled; use the local worker")
