"""Durable conservative free-tier reservations; no process-local fallback."""

from uuid import UUID

from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from fea_backend.errors import BackendError


class FreeTierGuard:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def _call(self, sql: str, values: dict[str, object]) -> None:
        try:
            with self.engine.begin() as connection:
                connection.execute(text("SET LOCAL statement_timeout='2000ms'"))
                connection.execute(text("SET LOCAL lock_timeout='1000ms'"))
                connection.execute(text(sql), values)
        except SQLAlchemyError as exc:
            state = str(getattr(getattr(exc, "orig", None), "sqlstate", ""))
            code = {
                "FQ101": "FREE_TIER_QUOTA_EXHAUSTED",
                "FQ102": "FREE_TIER_CAPACITY_REACHED",
            }.get(state, "FREE_TIER_GUARD_UNAVAILABLE")
            raise BackendError(code, "Free-tier admission denied; no automatic upgrade") from None

    def request(self, principal: UUID, operation: str) -> None:
        self._call(
            "SELECT fea.free_tier_api(:who,:operation)", {"who": principal, "operation": operation}
        )

    def storage(self, operation: str, amount: int) -> None:
        self._call(
            "SELECT fea.free_tier_storage(:operation,:amount)",
            {"operation": operation, "amount": amount},
        )
