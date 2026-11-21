"""Traceable physical locations for declared building static summaries."""

from typing import Literal, Self

from pydantic import Field, model_validator

from fea_backend.domain.models import Contract, Identifier, Positive, Scalar, Vector

STORY_FIELDS = (
    "story_translation",
    "story_rotation",
    "story_drift",
    "story_drift_ratio",
    "story_max_drift_ratio",
    "story_force",
    "story_moment",
)
PIER_FIELDS = ("pier_force", "pier_moment")


class BuildingResultLocation(Contract):
    building_id: Identifier
    story_id: Identifier
    definition_id: Identifier
    elevation: Scalar
    story_height: Positive
    basis: Literal[
        "declared_rigid_floor_reference",
        "paired_physical_nodes",
        "maximum_absolute_monitor_drift",
        "componentwise_monitor_extrema",
        "mesh_aligned_upper_assembly",
        "mesh_aligned_pier_interface",
    ]
    interface: Literal["level", "monitor", "bottom", "top"]
    reference_node_id: Identifier | None = Field(default=None, exclude_if=lambda v: v is None)
    monitor_pair_id: Identifier | None = Field(default=None, exclude_if=lambda v: v is None)
    top_node_id: Identifier | None = Field(default=None, exclude_if=lambda v: v is None)
    bottom_node_id: Identifier | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def provenance_matches(self) -> Self:
        pair = (self.monitor_pair_id, self.top_node_id, self.bottom_node_id)
        monitor = self.basis in {"paired_physical_nodes", "maximum_absolute_monitor_drift"}
        reference = self.basis == "declared_rigid_floor_reference"
        if (
            (monitor and (self.interface != "monitor" or any(v is None for v in pair)))
            or (not monitor and any(v is not None for v in pair))
            or (reference != (self.reference_node_id is not None))
            or (reference and self.interface != "level")
            or (self.basis == "componentwise_monitor_extrema" and self.interface != "level")
            or (self.basis == "mesh_aligned_upper_assembly" and self.interface != "bottom")
            or (
                self.basis == "mesh_aligned_pier_interface"
                and self.interface not in {"bottom", "top"}
            )
        ):
            raise ValueError("BUILDING_RESULT_INVALID: inconsistent location provenance")
        return self


class BuildingComponentControl(Contract):
    component: Literal["DX", "DY"]
    coordinates: Vector
    location: BuildingResultLocation

    @model_validator(mode="after")
    def monitor_control(self) -> Self:
        if self.location.basis != "maximum_absolute_monitor_drift":
            raise ValueError("BUILDING_RESULT_INVALID: component control requires a monitor")
        return self
