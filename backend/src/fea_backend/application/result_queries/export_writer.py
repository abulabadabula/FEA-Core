"""Streaming static exchange. Values come only from authenticated structured pages."""

import csv
import io
import json
from collections.abc import Callable, Iterable
from typing import BinaryIO

from fea_backend.domain.contracts import ResultField
from fea_backend.domain.exports import EXPORT_MAX_BYTES, EXPORT_MAX_ROWS
from fea_backend.errors import BackendError


def encoded(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


class BoundedSink:
    def __init__(self, stream: BinaryIO, max_bytes: int = EXPORT_MAX_BYTES) -> None:
        self.stream, self.max_bytes, self.written = stream, max_bytes, 0

    def write(self, text: str) -> None:
        data = text.encode("utf-8")
        if self.written + len(data) > self.max_bytes:
            raise BackendError(
                "EXPORT_BYTE_LIMIT", "Export exceeds its byte budget; narrow the scope"
            )
        self.stream.write(data)
        self.written += len(data)


def write_exchange(
    sink: BoundedSink,
    format: str,
    metadata: dict[str, object],
    rows: Iterable[ResultField],
    check: Callable[[], None],
) -> int:
    columns = tuple(ResultField.model_fields)
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")

    def csv_record(values: list[str]) -> None:
        buffer.seek(0)
        buffer.truncate()
        writer.writerow(values)
        sink.write(buffer.getvalue())

    if format == "json":
        sink.write(
            '{"schema_version":"fea-static-exchange/1","metadata":'
            + encoded(metadata)
            + ',"rows":['
        )
    elif format == "csv":
        # Every field cell is JSON, including strings/null/arrays: lossless typed CSV.
        # A metadata record also makes an empty selection independently traceable.
        csv_record(["record_type", "metadata_json", *columns])
        text = encoded(metadata)
        parts = max(1, (len(text) + 4095) // 4096)
        for part in range(parts):
            check()
            csv_record(
                [
                    "metadata",
                    encoded(
                        {
                            "part": part,
                            "parts": parts,
                            "text": text[part * 4096 : (part + 1) * 4096],
                        }
                    ),
                    *([""] * len(columns)),
                ]
            )
    else:
        raise BackendError(
            "EXPORT_FORMAT_UNSUPPORTED", "Only CSV and JSON static exchange are supported"
        )
    count = 0
    for row in rows:
        check()
        if count >= EXPORT_MAX_ROWS:
            raise BackendError(
                "EXPORT_ROW_LIMIT", "Export exceeds its row budget; narrow the scope"
            )
        value = row.model_dump(mode="json")
        if format == "json":
            sink.write(("," if count else "") + encoded(value))
        else:
            csv_record(
                [
                    "field",
                    "",
                    *[
                        encoded(
                            value.get(
                                column, [] if isinstance(getattr(row, column), tuple) else None
                            )
                        )
                        for column in columns
                    ],
                ]
            )
        count += 1
    check()
    if format == "json":
        sink.write('],"row_count":' + str(count) + "}\n")
    return count
