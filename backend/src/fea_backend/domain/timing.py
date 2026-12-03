"""Bounded monotonic durations. Missing stages were not measured, never zero-filled."""

from typing import Annotated, Literal

from pydantic import Field

from fea_backend.domain.models import Contract

StageName = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,47}$")]
Milliseconds = Annotated[float, Field(ge=0, le=86400000, allow_inf_nan=False)]
StageTimings = Annotated[dict[StageName, Milliseconds], Field(max_length=32)]


class QueueTiming(Contract):
    created_to_received_ms: Milliseconds | None
    received_to_claim_ms: Milliseconds
    delivery_count: Annotated[int, Field(strict=True, ge=1, le=100)] | None


class OutputTransfer(Contract):
    name: Literal[
        "receipt.json", "output.pack", "outcome.json", "header.json", "raw.json",
        "fields.bin", "fields.jsonl", "progress.jsonl",
    ]
    bytes_read: Annotated[int, Field(strict=True, ge=0, le=1048576)]
    elapsed_ms: Milliseconds


OutputTransfers = Annotated[tuple[OutputTransfer, ...], Field(max_length=7)]
