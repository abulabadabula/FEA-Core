"""Versioned orthogonal frame geometry. Sections and engineering boundary data are explicit."""

import json
from typing import Any

from pydantic import ValidationError

from fea_backend.domain.models import CanonicalModel, Frame2D, Frame3D, Node
from fea_backend.domain.proposals import FrameTemplate
from fea_backend.errors import BackendError


def geometry(spec: FrameTemplate) -> tuple[tuple[Node, ...], tuple[Frame2D | Frame3D, ...]]:
    scale = 1000 if spec.length_unit == "mm" else 1

    def positions(values: tuple[float, ...]) -> list[float]:
        result = [0.0]
        for value in values:
            result.append(result[-1] + value / scale)
        return result

    xs, ys, levels = (
        positions(spec.spans_x),
        positions(spec.spans_y),
        positions(spec.storey_heights),
    )
    origin = tuple(v / scale for v in spec.origin)
    nodes = []
    frames: list[Frame2D | Frame3D] = []

    def identifier(i: int, j: int, k: int) -> str:
        return f"{spec.prefix}:n:{i}:{j}:{k}"

    def frame(axis: str, i: int, j: int, k: int, end: tuple[int, int, int]) -> None:
        section = spec.column_section_id if axis == "column" else spec.beam_section_id
        pair = identifier(i, j, k), identifier(*end)
        name = f"{spec.prefix}:{axis}:{i}:{j}:{k}"
        frames.append(
            Frame2D(id=name, node_ids=pair, section_id=section)
            if spec.dimension == 2
            else Frame3D(id=name, node_ids=pair, section_id=section)
        )

    for k, level in enumerate(levels):
        for j, y in enumerate(ys):
            for i, x in enumerate(xs):
                coordinates = (
                    (origin[0] + x, origin[1] + level, 0.0)
                    if spec.dimension == 2
                    else (origin[0] + x, origin[1] + y, origin[2] + level)
                )
                nodes.append(Node(id=identifier(i, j, k), coordinates=coordinates))
                if k < len(levels) - 1:
                    frame("column", i, j, k, (i, j, k + 1))
                if k > 0 and i < len(xs) - 1:
                    frame("beam_x", i, j, k, (i + 1, j, k))
                if k > 0 and j < len(ys) - 1:
                    frame("beam_y", i, j, k, (i, j + 1, k))
    if len(frames) > 30000:
        raise BackendError("TEMPLATE_TOO_LARGE", "Template frame budget exceeded")
    return tuple(nodes), tuple(frames)


def expand(model: CanonicalModel, spec: FrameTemplate) -> CanonicalModel:
    if spec.dimension != model.dimension:
        raise BackendError("DIMENSION_INVALID", "Template and base dimensions differ")
    data: dict[str, Any] = json.loads(model.model_dump_json())
    records = data["metadata"].get("m19_templates", {})
    if not isinstance(records, dict):
        raise BackendError("TEMPLATE_BASE_CHANGED", "Template provenance is not a mapping")
    old = records.get(spec.prefix)
    if old is not None:
        try:
            previous = FrameTemplate.model_validate(old)
        except ValidationError:
            raise BackendError(
                "TEMPLATE_BASE_CHANGED", "Invalid previous template provenance"
            ) from None
        old_nodes, old_frames = geometry(previous)
        for domain, expected in (("nodes", old_nodes), ("elements", old_frames)):
            by_id = {v["id"]: v for v in data[domain]}
            if any(by_id.get(v.id) != v.model_dump(mode="json") for v in expected):
                raise BackendError(
                    "TEMPLATE_BASE_CHANGED", "Generated geometry changed; review explicit commands"
                )
            removed = {v.id for v in expected}
            data[domain] = [v for v in data[domain] if v["id"] not in removed]
    try:
        nodes, frames = geometry(spec)
    except ValidationError:
        raise BackendError(
            "COMMAND_INPUT_INVALID", "Template coordinates exceed finite limits"
        ) from None
    existing = {
        v.get("id")
        for name, values in data.items()
        if isinstance(values, list)
        for v in values
        if isinstance(v, dict)
    }
    if existing & {v.id for v in (*nodes, *frames)}:
        raise BackendError("COMMAND_ID_EXISTS", "Template identifiers already exist")
    data["nodes"].extend(v.model_dump(mode="json") for v in nodes)
    data["elements"].extend(v.model_dump(mode="json") for v in frames)
    records[spec.prefix] = spec.model_dump(mode="json")
    data["metadata"]["m19_templates"] = records
    return CanonicalModel.model_validate(data)
