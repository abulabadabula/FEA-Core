"""Resolve saved-model query boundaries independently of the quantity being read."""

from dataclasses import dataclass
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, JsonValue, model_validator

from fea_backend.domain.compilation import CompileSettings
from fea_backend.domain.models import Contract, Identifier, Vector
from fea_backend.domain.publication import RevisionDetail
from fea_backend.errors import BackendError

Axis = Literal["X", "Y", "Z"]
AXIS_INDEX: dict[Axis, int] = {"X": 0, "Y": 1, "Z": 2}
_GEOMETRY = CompileSettings()
Coordinate = Annotated[
    float, Field(strict=True, ge=-_GEOMETRY.coordinate_limit, le=_GEOMETRY.coordinate_limit)
]
NamedBoundary = Annotated[str, Field(min_length=1, max_length=128)]
StoryRef = Identifier | Annotated[int, Field(strict=True, ge=1, le=100)]
ScopeSource = Literal["whole_model", "selection", "entities", "coordinates", "group", "stories"]


class AxisInterval(Contract):
    axis: Axis
    lower_m: Coordinate
    upper_m: Coordinate

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.lower_m > self.upper_m:
            raise ValueError("Range lower bound must not exceed its upper bound")
        return self


class StoryRange(Contract):
    start: StoryRef
    end: StoryRef


class ScopeSpec(Contract):
    """An explicit empty object means the whole model; criteria intersect."""

    entity_ids: Annotated[tuple[Identifier, ...], Field(min_length=1, max_length=64)] | None = None
    use_selection: bool = False
    bounds: Annotated[tuple[AxisInterval, ...], Field(max_length=3)] = ()
    group: NamedBoundary | None = None
    stories: StoryRange | None = None

    @model_validator(mode="after")
    def unambiguous(self) -> Self:
        if sum((self.use_selection, self.entity_ids is not None, self.group is not None)) > 1:
            raise ValueError("Choose one of entity IDs, selection or named group")
        if len({bound.axis for bound in self.bounds}) != len(self.bounds):
            raise ValueError("Specify each axis at most once")
        if self.stories is not None and any(bound.axis == "Z" for bound in self.bounds):
            raise ValueError("Choose a story interval or explicit Z bounds")
        return self


@dataclass(frozen=True)
class ResolvedScope:
    project_id: UUID
    revision_id: UUID
    entity_ids: frozenset[str] | None
    bounds: tuple[AxisInterval, ...]
    source: ScopeSource
    tolerance_m: float = _GEOMETRY.length_tolerance
    group_id: str | None = None
    story_ids: tuple[str, str] | None = None

    def require_revision(self, project_id: UUID, revision_id: UUID) -> None:
        if (self.project_id, self.revision_id) != (project_id, revision_id):
            raise BackendError("PRECONDITION_FAILED", "Resolve the scope for the current revision.")

    def includes_entity(self, entity_id: str) -> bool:
        return self.entity_ids is None or entity_id in self.entity_ids

    def contains_point(self, entity_id: str, point: Vector) -> bool:
        return self.includes_entity(entity_id) and all(
            bound.lower_m - self.tolerance_m
            <= point[AXIS_INDEX[bound.axis]]
            <= bound.upper_m + self.tolerance_m
            for bound in self.bounds
        )

    def clip_segment(
        self, entity_id: str, start: Vector, end: Vector
    ) -> tuple[float, float] | None:
        """Return the interval in segment parameter [0, 1], including boundary contact."""
        if not self.includes_entity(entity_id):
            return None
        first, last = 0.0, 1.0
        for bound in self.bounds:
            axis = AXIS_INDEX[bound.axis]
            origin = start[axis]
            delta = end[axis] - origin
            if delta == 0:
                if (
                    not bound.lower_m - self.tolerance_m
                    <= origin
                    <= bound.upper_m + self.tolerance_m
                ):
                    return None
                continue
            entry = (bound.lower_m - origin) / delta
            exit_ = (bound.upper_m - origin) / delta
            first, last = max(first, min(entry, exit_)), min(last, max(entry, exit_))
            if first > last:
                return None
        return first, last

    def summary(self) -> dict[str, JsonValue]:
        return {
            "source": self.source,
            "entity_count": len(self.entity_ids) if self.entity_ids is not None else None,
            "bounds": [bound.model_dump(mode="json") for bound in self.bounds],
            "boundary": "closed",
            "tolerance_m": self.tolerance_m,
            **({"group_id": self.group_id} if self.group_id else {}),
            **({"story_ids": list(self.story_ids)} if self.story_ids else {}),
        }


class QueryContext(Contract):
    """Journaled inputs for reproducing the exact scope on the immutable revision."""

    project_id: UUID
    revision_id: UUID
    case_id: Identifier
    direction: Axis | None = None
    scope: ScopeSpec
    selection: Annotated[tuple[Identifier, ...], Field(max_length=20)] = ()

    def applies(self, project_id: UUID, revision_id: UUID) -> bool:
        return (self.project_id, self.revision_id) == (project_id, revision_id)


def _story_bounds(
    revision: RevisionDetail, refs: StoryRange
) -> tuple[AxisInterval, tuple[str, str]]:
    building = revision.canonical_model.building
    if revision.canonical_model.dimension != 3 or building is None:
        raise BackendError("PRECONDITION_FAILED", "This revision has no saved 3D building stories.")
    by_id = {story.id: story for story in building.stories}
    endpoints = [
        (building.stories[ref - 1] if ref <= len(building.stories) else None)
        if isinstance(ref, int)
        else by_id.get(ref)
        for ref in (refs.start, refs.end)
    ]
    first, last = endpoints
    if first is None or last is None:
        raise BackendError(
            "PRECONDITION_FAILED", "One or both stories are absent from this revision."
        )
    lower, upper = sorted((first, last), key=lambda story: story.elevation)
    return (
        AxisInterval(axis="Z", lower_m=lower.elevation, upper_m=upper.elevation),
        (lower.id, upper.id),
    )


def resolve_scope(
    project_id: UUID,
    revision: RevisionDetail,
    spec: ScopeSpec,
    *,
    selected: tuple[str, ...] = (),
) -> ResolvedScope:
    model = revision.canonical_model
    if model.dimension == 2 and any(bound.axis == "Z" for bound in spec.bounds):
        raise BackendError("PRECONDITION_FAILED", "A planar query uses only X and Y bounds.")

    source: ScopeSource = "coordinates" if spec.bounds else "whole_model"
    bounds = spec.bounds
    story_ids = None
    if spec.stories is not None:
        story_interval, story_ids = _story_bounds(revision, spec.stories)
        bounds = (*bounds, story_interval)
        source = "stories"
    references = spec.entity_ids
    group_id = None
    if spec.use_selection:
        source = "selection"
        references = selected
        if not references:
            raise BackendError("PRECONDITION_FAILED", "Select model nodes or elements first.")
    elif spec.group is not None:
        source = "group"
        groups = [group for group in model.groups if group.id == spec.group]
        if not groups:
            name = spec.group.strip().casefold()
            groups = [group for group in model.groups if group.name.strip().casefold() == name]
        if len(groups) != 1:
            raise BackendError("PRECONDITION_FAILED", "Provide a unique saved group name or ID.")
        (group,) = groups
        group_id = group.id
        references = group.entity_ids
    elif references is not None:
        source = "entities"

    if references is not None:
        known = {node.id for node in model.nodes} | {element.id for element in model.elements}
        if not known.issuperset(references):
            raise BackendError(
                "PRECONDITION_FAILED", "The scope contains objects absent from the saved model."
            )
    return ResolvedScope(
        project_id,
        revision.metadata.revision_id,
        frozenset(references) if references is not None else None,
        tuple(sorted(bounds, key=lambda bound: AXIS_INDEX[bound.axis])),
        source,
        group_id=group_id,
        story_ids=story_ids,
    )
