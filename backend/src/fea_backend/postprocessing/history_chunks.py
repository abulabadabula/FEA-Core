"""Bounded slicing of completed local histories; no interpolation or peak reconstruction."""

from typing import Any, Iterator

from fea_backend.domain.history_chunks import HistoryChunk, HistorySample
from fea_backend.errors import BackendError


def history_chunks(
    result: dict[str, Any],
    field: str,
    entity_indices: tuple[int, ...],
    *,
    first_time_index: int = 0,
    last_time_index: int = 50000,
    chunk_samples: int = 128,
) -> Iterator[HistoryChunk]:
    """Indices refer to channels for signed responses and physical DOFs otherwise.

    Querying a skipped output step never fabricates a value. Exact internal-step
    extrema remain in the original result independently of these sample chunks.
    """
    allowed = {
        "signed_responses", "displacements", "velocities",
        "relative_accelerations", "absolute_accelerations",
    }
    if (
        field not in allowed or not entity_indices or len(entity_indices) > 6000
        or len(set(entity_indices)) != len(entity_indices) or min(entity_indices) < 0
        or not 1 <= chunk_samples <= 256
        or chunk_samples * len(entity_indices) > 65536
        or not 0 <= first_time_index <= last_time_index <= 50000
    ):
        raise BackendError("HISTORY_QUERY_INVALID", "Invalid bounded history query")
    if result.get("analysis") == "linear_modal_time_history":
        if field not in result:
            raise BackendError("HISTORY_FIELD_UNAVAILABLE", field)
        rows = (
            (step, time, values)
            for step, time, values in zip(result["steps"], result["times"], result[field], strict=True)
        )
    elif result.get("analysis") == "nonlinear_direct_time_history":
        rows = ((s["step"], s["time"], s.get(field)) for s in result["samples"])
    else:
        raise BackendError("HISTORY_KIND_UNSUPPORTED", "A completed dynamic history is required")
    pending = []
    for step, time, values in rows:
        if not first_time_index <= step <= last_time_index:
            continue
        if values is None or max(entity_indices) >= len(values):
            raise BackendError("HISTORY_FIELD_UNAVAILABLE", "Field or entity index unavailable")
        pending.append(HistorySample(
            time_index=step, time_s=time, values=tuple(values[i] for i in entity_indices),
        ))
        if len(pending) == chunk_samples:
            yield HistoryChunk(field=field, entity_indices=entity_indices, samples=tuple(pending))
            pending = []
    if pending:
        yield HistoryChunk(field=field, entity_indices=entity_indices, samples=tuple(pending))
