"""Streaming JSON history packaging with bounded, separately hashed time/entity tiles."""

import json
import hashlib
from collections.abc import Callable
from pathlib import Path

from fea_backend.domain.history_index import (
    HistoryArtifactIndex, HistoryBlockRange, HistoryRange, HistoryStoredBlock,
)
from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError


def encode(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def write_history_artifact(
    receipt: dict, target: Path, maximum: int, check: Callable[[], None],
) -> tuple[HistoryArtifactIndex, dict]:
    """One JSON artifact avoids partial multi-artifact publication and reference races.

    The compact receipt retains provenance/quality/extrema. Full-step modal state
    and sampled responses are written once in independently checked tiles.
    """
    result = receipt["result"]["result"]
    compact_result = {key: value for key, value in result.items() if key not in {
        "signed_responses", "relative_accelerations", "absolute_accelerations",
        "modal_coordinates", "modal",
    }}
    compact = {**receipt, "storage": "fea-history-index/1",
               "result": {**receipt["result"], "result": compact_result}}
    data = encode(compact)
    if len(data) > 2097152:
        raise BackendError("OUTPUT_LIMIT", "History compact receipt exceeds index budget")
    blocks = []
    total = 0
    checksum = hashlib.sha256()
    with target.open("xb") as stream:
        def write(value: bytes) -> None:
            nonlocal total
            check()
            if total + len(value) > maximum:
                raise BackendError("OUTPUT_LIMIT", "Indexed history exceeds artifact byte budget")
            stream.write(value)
            checksum.update(value)
            total += len(value)

        write(b'{"receipt":')
        metadata = HistoryRange(offset=total, length=len(data), checksum=digest(data))
        write(data)
        write(b',"blocks":[')
        for field in ("signed_responses", "relative_accelerations", "absolute_accelerations", "modal_coordinates"):
            values = result[field]
            if not values or not values[0]:
                raise BackendError("HISTORY_OUTPUT_INVALID", "Empty history response matrix")
            if any(len(row) != len(values[0]) for row in values):
                raise BackendError("HISTORY_OUTPUT_INVALID", "Ragged history response matrix")
            steps = list(range(len(values))) if field == "modal_coordinates" else result["steps"]
            times = [i * result["settings"]["grid"]["dt"] for i in steps]
            if len(values) != len(steps):
                raise BackendError("HISTORY_OUTPUT_INVALID", "History response shape differs")
            for row in range(0, len(steps), 128):
                for entity in range(0, len(values[0]), 512):
                    if len(blocks) >= 4096:
                        raise BackendError("OUTPUT_LIMIT", "History block-count budget exceeded")
                    selected = steps[row:row + 128]
                    block = HistoryStoredBlock(field=field, entity_start=entity,
                        time_indices=tuple(selected), times_s=tuple(times[row:row + 128]),
                        values=tuple(tuple(v[entity:entity + 512]) for v in values[row:row + 128]))
                    encoded = encode(block.model_dump(mode="json"))
                    if blocks:
                        write(b',')
                    reference = HistoryBlockRange(offset=total, length=len(encoded), checksum=digest(encoded),
                        field=field, entity_start=entity, entity_count=len(block.values[0]),
                        first_time_index=selected[0], last_time_index=selected[-1], sample_count=len(selected))
                    write(encoded)
                    blocks.append(reference)
        write(b']}')
    return HistoryArtifactIndex(receipt=metadata, blocks=tuple(blocks), artifact_bytes=total,
                                artifact_checksum="sha256:" + checksum.hexdigest()), compact
