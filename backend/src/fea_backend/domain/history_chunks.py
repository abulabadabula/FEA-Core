"""Bounded signed history exchange retaining original integration indices."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from fea_backend.domain.models import Contract, Scalar


class HistorySample(Contract):
    time_index: Annotated[int, Field(strict=True, ge=0)]
    time_s: Annotated[float, Field(ge=0, allow_inf_nan=False)]
    values: Annotated[tuple[Scalar, ...], Field(min_length=1, max_length=6000)]


class HistoryChunk(Contract):
    schema_version: Literal["fea-history-chunk/1"] = "fea-history-chunk/1"
    field: Literal[
        "signed_responses", "displacements", "velocities",
        "relative_accelerations", "absolute_accelerations",
    ]
    entity_indices: Annotated[tuple[int, ...], Field(min_length=1, max_length=6000)]
    samples: Annotated[tuple[HistorySample, ...], Field(min_length=1, max_length=256)]
    precision: Literal["float64"] = "float64"

    @model_validator(mode="after")
    def shape_and_order(self) -> Self:
        if (
            min(self.entity_indices) < 0
            or len(set(self.entity_indices)) != len(self.entity_indices)
            or len(self.entity_indices) * len(self.samples) > 65536
            or any(len(s.values) != len(self.entity_indices) for s in self.samples)
            or any(
                b.time_index <= a.time_index or b.time_s <= a.time_s
                for a, b in zip(self.samples, self.samples[1:])
            )
        ):
            raise ValueError("HISTORY_CHUNK_SHAPE_OR_ORDER")
        return self
