"""Public service observations; credentials and internal paths are never included."""

from typing import Literal

from fea_backend.domain.models import Contract

RuntimeCheck = Literal[
    "not_checked",
    "not_configured",
    "unavailable",
    "ok",
    "migration_required",
    "rls_invalid",
    "target_probe_required",
    "not_required",
    "configured",
    "manual_recovery",
]


class RuntimeReadiness(Contract):
    status: Literal["ready", "not_ready"]
    code: Literal["READY", "DEPENDENCIES_UNAVAILABLE"]
    mode: Literal["analysis", "modeling_only"]
    checks: dict[str, RuntimeCheck]
