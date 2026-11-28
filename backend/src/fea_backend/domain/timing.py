"""Bounded monotonic durations. Missing stages were not measured, never zero-filled."""

from typing import Annotated

from pydantic import Field

StageName = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,47}$")]
Milliseconds = Annotated[float, Field(ge=0, le=86400000, allow_inf_nan=False)]
StageTimings = Annotated[dict[StageName, Milliseconds], Field(max_length=32)]
