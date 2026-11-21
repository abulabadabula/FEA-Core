"""Database-clock operational leases; no credentials, tenant content or solver execution."""

import json
import threading
from types import TracebackType
from typing import Self
from uuid import uuid4

from sqlalchemy import Engine, text

from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.engine import ensure_runtime_role
from fea_backend.solvers.registry import SolverRegistry


def registry_hash(registry: SolverRegistry) -> str:
    values = [
        {"key": item.registration.key, "verification": item.verification.model_dump(mode="json")}
        for item in registry.available()
    ]
    return digest(json.dumps(values, sort_keys=True, separators=(",", ":")).encode())


class ServiceLease:
    def __init__(self, engine: Engine, component: str, store_id: str, registry: SolverRegistry):
        self.engine, self.component, self.store_id = engine, component, store_id
        self.fingerprint, self.id = registry_hash(registry), uuid4()
        self.stop = threading.Event()
        self.failed = threading.Event()
        self.thread = threading.Thread(target=self._heartbeat, daemon=True)

    def renew(self) -> None:
        with self.engine.begin() as conn:
            ensure_runtime_role(conn, allow_queue_worker=True)
            if conn.scalar(text("SELECT fea.is_queue_worker()")) is not True:
                raise BackendError("QUEUE_WORKER_ROLE_REQUIRED", "Dedicated worker role required")
            conn.execute(text("SET LOCAL statement_timeout='5000'"))
            conn.execute(
                text("""
                INSERT INTO fea.runtime_services
                    (id,component,store_id,registry_hash,heartbeat_at,expires_at)
                VALUES (:id,:component,:store,:hash,clock_timestamp(),
                        clock_timestamp()+interval '15s')
                ON CONFLICT (id) DO UPDATE SET heartbeat_at=clock_timestamp(),
                    expires_at=clock_timestamp()+interval '15s'
            """),
                {
                    "id": self.id,
                    "component": self.component,
                    "store": self.store_id,
                    "hash": self.fingerprint,
                },
            )
            conn.execute(
                text(
                    "DELETE FROM fea.runtime_services "
                    "WHERE expires_at < clock_timestamp()-interval '1 day'"
                )
            )

    def _heartbeat(self) -> None:
        while not self.stop.wait(2):
            try:
                self.renew()
            except Exception:
                self.failed.set()
                return

    def require_live(self) -> None:
        if self.failed.is_set():
            raise BackendError("SERVICE_LEASE_LOST", "Runtime registration could not be renewed")

    def __enter__(self) -> Self:
        self.renew()
        self.thread.start()
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.stop.set()
        self.thread.join(timeout=10)
        try:
            with self.engine.begin() as conn:
                conn.execute(text("DELETE FROM fea.runtime_services WHERE id=:id"), {"id": self.id})
        except Exception:
            pass  # Database-clock expiry remains authoritative after a disconnect.
