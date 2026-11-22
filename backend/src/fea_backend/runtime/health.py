"""Bounded, credential-safe observed readiness and explicit operator diagnostics."""

import io
import os
import platform
from importlib.metadata import version
from uuid import uuid4

from sqlalchemy import Engine, text

from fea_backend.config import Settings
from fea_backend.domain.runtime import RuntimeReadiness
from fea_backend.infrastructure.artifacts.factory import artifact_store
from fea_backend.infrastructure.db.engine import ensure_runtime_role
from fea_backend.runtime.services import registry_hash
from fea_backend.solvers.registry import SolverRegistry, production_registry

HEAD = "0027_material_static_diagnostics"


def readiness(
    settings: Settings, engine: Engine | None, registry: SolverRegistry
) -> dict[str, object]:
    checks = {
        key: "not_checked"
        for key in ("database", "schema", "role", "storage", "engines", "worker", "scheduler")
    }
    checks["database"] = "not_configured" if engine is None else "unavailable"
    database_ok = False
    if engine is not None:
        try:
            with engine.begin() as conn:
                conn.execute(text("SET LOCAL statement_timeout='2000'"))
                conn.execute(text("SET LOCAL lock_timeout='1000'"))
                conn.execute(text("SELECT 1"))
                checks["database"] = "ok"
                ensure_runtime_role(conn)
                checks["role"] = "ok"
                head = conn.scalar(text("SELECT version_num FROM fea.alembic_version"))
                checks["schema"] = "ok" if head == HEAD else "migration_required"
                flags = conn.scalar(
                    text("""
                    SELECT bool_and(c.relrowsecurity AND c.relforcerowsecurity)
                    FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                    WHERE n.nspname='fea' AND c.relkind='r'
                    AND c.relname NOT IN
                        ('alembic_version','auth_credentials','identity_bindings')
                """)
                )
                if flags is not True:
                    checks["role"] = "rls_invalid"
                database_ok = checks["role"] == checks["schema"] == "ok"
        except Exception:
            if checks["database"] == "ok":
                checks["role" if checks["role"] != "ok" else "schema"] = "unavailable"
    # All filesystem/remote I/O occurs outside database transactions.
    modeling_only = settings.execution_mode == "modeling_only" or (
        settings.execution_mode == "vercel" and not settings.solver_allowlist
    )
    if database_ok and modeling_only:
        for component in ("storage", "engines", "worker", "scheduler"):
            checks[component] = "not_required"
    elif database_ok and engine is not None and settings.execution_mode == "vercel":
        # Configuration/catalog checks only: never a sentinel, snapshot API or numerical probe.
        checks["storage"] = (
            "configured" if settings.artifact_backend == "supabase" else "unavailable"
        )
        checks["snapshot"] = "configured" if settings.cloud_snapshot_id else "unavailable"
        checks["worker"] = "not_required"  # One private consumer per notification.
        checks["scheduler"] = "manual_recovery"
        checks["queue"] = checks["admission"] = "unavailable"
        checks["engines"] = "ok" if len(registry.available()) == 1 else "unavailable"
        try:
            with engine.begin() as conn:
                conn.execute(text("SET LOCAL statement_timeout='2000'"))
                evidence = conn.scalar(text("SELECT fea.free_cloud_status()"))
            if isinstance(evidence, dict):
                checks["queue"] = (
                    "configured" if evidence.get("profile_valid") is True else "unavailable"
                )
                checks["admission"] = (
                    "ok"
                    if evidence.get("accepting") is True
                    and evidence.get("resource_available") is True
                    else "unavailable"
                )
        except Exception:
            pass
    elif database_ok and engine is not None:
        try:
            if settings.artifact_backend != "local":
                checks["storage"] = "target_probe_required"
            else:
                store = artifact_store(settings)
                # Reuse one probe namespace so repeated readiness checks leave no directory tree.
                name = "/".join(["0" * 32] * 3 + [uuid4().hex]) + ".bin"
                try:
                    descriptor = store.put_new(name, io.BytesIO(b"fea-readiness/1"))
                    with store.open_range(name, expected=descriptor) as chunks:
                        if b"".join(chunks) != b"fea-readiness/1":
                            raise ValueError("Storage probe mismatch")
                    checks["storage"] = "ok"
                finally:
                    store.delete(name)
                available = registry.available()
                checks["engines"] = (
                    "ok" if len(available) == len(settings.solver_allowlist) else "unavailable"
                )
                if not settings.solver_allowlist:
                    checks["worker"] = checks["scheduler"] = "not_required"
                else:
                    with engine.begin() as conn:
                        conn.execute(text("SET LOCAL statement_timeout='2000'"))
                        for component in ("worker", "scheduler"):
                            found = conn.scalar(
                                text("""
                                SELECT EXISTS(SELECT 1 FROM fea.runtime_services
                                WHERE component=:component AND store_id=:store
                                  AND registry_hash=:hash AND expires_at > clock_timestamp())
                            """),
                                {
                                    "component": component,
                                    "store": store.store_id,
                                    "hash": registry_hash(registry),
                                },
                            )
                            checks[component] = "ok" if found else "unavailable"
        except Exception:
            if checks["storage"] != "ok":
                checks["storage"] = "unavailable"
            else:
                checks["worker"] = checks["scheduler"] = "unavailable"
    good = all(
        value in {"ok", "not_required", "configured", "manual_recovery"}
        for value in checks.values()
    )
    return RuntimeReadiness.model_validate(
        {
            "status": "ready" if good else "not_ready",
            "code": "READY" if good else "DEPENDENCIES_UNAVAILABLE",
            "mode": "analysis" if settings.effective_solver_allowlist else "modeling_only",
            "checks": checks,
        }
    ).model_dump(mode="json")


def diagnostics(settings: Settings, *, check_services: bool) -> dict[str, object]:
    from fea_backend import __version__
    from fea_backend.infrastructure.db.engine import make_engine

    registry = production_registry(
        settings.solver_allowlist, offline_receipt=settings.execution_mode == "vercel"
    )
    available = registry.available()
    enabled = {item.capabilities.engine for item in available}
    missing = sorted(set(settings.solver_allowlist) - enabled)
    isolation_ok = not settings.solver_allowlist or os.name == "nt"
    cpu_ok = settings.worker_processes * settings.blas_threads <= (os.cpu_count() or 1)
    output: dict[str, object] = {
        "status": "ok" if not missing and isolation_ok and cpu_ok else "not_ready",
        "code": "ENGINE_UNAVAILABLE"
        if missing
        else (
            "PROCESS_ISOLATION_UNAVAILABLE"
            if not isolation_ok
            else ("CONFIG_WORKER_THREADS" if not cpu_ok else "RUNTIME_CONFIGURATION_OK")
        ),
        "version": __version__,
        "configuration": settings.diagnostic(),
        "runtime": {
            "python": platform.python_version(),
            "platform": platform.system(),
            "numpy": version("numpy"),
            "scipy": version("scipy"),
            "worker_isolation": "available" if os.name == "nt" else "not_verified",
            "logical_cpus": os.cpu_count() or 1,
        },
        "solver_capabilities": [a.capabilities.model_dump(mode="json") for a in available],
        "unavailable_engines": missing,
        "services": "not_checked",
    }
    if check_services:
        engine = (
            make_engine(settings.database_url.get_secret_value()) if settings.database_url else None
        )
        try:
            services = readiness(settings, engine, registry)
            output["services"] = services
            if services["status"] != "ready":
                output["status"] = "not_ready"
                output["code"] = "DEPENDENCIES_UNAVAILABLE"
        finally:
            if engine is not None:
                engine.dispose()
    return output
