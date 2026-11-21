"""Credential-free exchange formatting inside the existing Windows Job Object limits."""

import json
import sys
from collections.abc import Iterator
from pathlib import Path

from fea_backend.application.result_queries.export_writer import BoundedSink, write_exchange
from fea_backend.domain.contracts import ResultField
from fea_backend.domain.exports import StaticExportMetadata
from fea_backend.errors import BackendError
from fea_backend.workers.runner.numerical import read_small


def main() -> int:
    directory = Path.cwd()
    try:
        metadata = StaticExportMetadata.model_validate_json(
            read_small(directory.parent / "metadata.json", 1_048_576)
        ).model_dump(mode="json")

        def check() -> None:
            if (directory / "cancel.signal").exists():
                raise BackendError("CANCELLED", "Exchange formatting cancelled")

        def rows() -> Iterator[ResultField]:
            with (directory.parent / "rows.jsonl").open("rb") as source:
                while line := source.readline(65_537):
                    if len(line) > 65_536 or not line.endswith(b"\n"):
                        raise BackendError("EXPORT_INPUT_INVALID", "Invalid field row")
                    yield ResultField.model_validate_json(line)

        format = sys.argv[1]
        with (directory / ("export." + format)).open("xb") as stream:
            count = write_exchange(BoundedSink(stream), format, metadata, rows(), check)
        (directory / "outcome.json").write_text(
            json.dumps({"rows": count, "error_code": None}), encoding="utf-8"
        )
        return 0
    except BackendError as exc:
        (directory / "outcome.json").write_text(
            json.dumps({"error_code": exc.code}), encoding="utf-8"
        )
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
