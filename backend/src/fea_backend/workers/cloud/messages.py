"""Credential-free queue signal; the database remains the source of truth."""

from dataclasses import dataclass
from datetime import datetime
from time import perf_counter
from typing import Annotated
from uuid import UUID

from pydantic import Field

from fea_backend.domain.models import Contract
from fea_backend.domain.timing import QueueTiming

TOPIC = "fea-core-native-free-v1"


class Notification(Contract):
    job_id: UUID
    generation: Annotated[int, Field(strict=True, ge=1, le=3)]


@dataclass(frozen=True)
class QueueDelivery:
    created_at: datetime
    received_at: datetime
    received_tick: float
    delivery_count: int

    def claimed(self) -> QueueTiming:
        # Cross-system UTC clocks are approximate. Suppress implausible intervals.
        delivery_ms = (
            (self.received_at - self.created_at).total_seconds() * 1000
            if self.created_at.tzinfo is not None else -1
        )
        return QueueTiming(
            created_to_received_ms=delivery_ms if 0 <= delivery_ms <= 900000 else None,
            received_to_claim_ms=(perf_counter() - self.received_tick) * 1000,
            delivery_count=self.delivery_count if 1 <= self.delivery_count <= 100 else None,
        )
