"""Bounded, lossless statistical CSV formatting of a checked spectrum exchange."""

import csv
import io
from collections.abc import Callable
from uuid import UUID

from fea_backend.application.result_queries.export_writer import BoundedSink, encoded
from fea_backend.domain.compilation import Hash
from fea_backend.domain.exports import EXPORT_MAX_ROWS
from fea_backend.domain.spectrum_csv import SpectrumCSVDirection, SpectrumCSVMetadata
from fea_backend.domain.spectrum_exchange import SpectrumExchange
from fea_backend.errors import BackendError

SPECTRUM_CSV_COLUMNS = (
    "index",
    "entity_id",
    "analysis_entity_id",
    "field",
    "component",
    "unit",
    "peak",
    "directional_peaks",
)


def write_spectrum_csv(
    sink: BoundedSink,
    exchange: SpectrumExchange,
    source_checksum: Hash,
    check: Callable[[], None],
    *,
    max_rows: int = EXPORT_MAX_ROWS,
    export_job_id: UUID | None = None,
    export_attempt_id: UUID | None = None,
) -> int:
    check()
    result = exchange.receipt.raw.result
    if len(result.channels) > min(max_rows, EXPORT_MAX_ROWS):
        raise BackendError("EXPORT_ROW_LIMIT", "Spectrum export exceeds its row budget")
    metadata = SpectrumCSVMetadata(
        export_job_id=export_job_id,
        export_attempt_id=export_attempt_id,
        source_exchange_checksum=source_checksum,
        source=exchange.metadata,
        frozen=exchange.receipt.frozen,
        modal_quality=exchange.receipt.modal_quality,
        quality=exchange.receipt.quality,
        directions=tuple(
            SpectrumCSVDirection(direction=d.direction, mass_ratio=d.mass_ratio)
            for d in result.directions
        ),
        warnings=result.warnings,
    )
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")

    def record(values: list[str]) -> None:
        check()
        buffer.seek(0)
        buffer.truncate()
        writer.writerow(values)
        sink.write(buffer.getvalue())

    record(["record_type", "metadata_json", *SPECTRUM_CSV_COLUMNS])
    text = encoded(metadata.model_dump(mode="json"))
    parts = max(1, (len(text) + 4095) // 4096)
    for part in range(parts):
        record(
            [
                "metadata",
                encoded(
                    {"part": part, "parts": parts, "text": text[part * 4096 : (part + 1) * 4096]}
                ),
                *([""] * len(SPECTRUM_CSV_COLUMNS)),
            ]
        )
    for i, channel in enumerate(result.channels):
        record(
            [
                "peak",
                "",
                encoded(i),
                encoded(channel.entity_id),
                encoded(channel.analysis_entity_id),
                encoded(channel.field),
                encoded(channel.component),
                encoded(channel.unit),
                encoded(result.peaks[i]),
                encoded([d.peaks[i] for d in result.directions]),
            ]
        )
    check()
    return len(result.channels)
