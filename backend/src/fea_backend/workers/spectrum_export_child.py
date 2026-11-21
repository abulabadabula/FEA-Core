"""Credential-free spectrum CSV formatting in the shared bounded process monitor."""

import hashlib
import json
import sys
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError

from fea_backend.application.result_queries.export_writer import BoundedSink
from fea_backend.application.result_queries.spectrum_writer import write_spectrum_csv
from fea_backend.domain.serialization import digest
from fea_backend.domain.spectrum_csv import SpectrumCSVReceipt
from fea_backend.domain.spectrum_exchange import SPECTRUM_EXCHANGE_BYTES, SpectrumExchange
from fea_backend.errors import BackendError
from fea_backend.workers.runner.numerical import read_small


def main() -> int:
    directory = Path.cwd()
    target = directory / "export.csv"
    created = False
    outcome = directory / "outcome.json"

    def check() -> None:
        if (directory / "cancel.signal").exists():
            raise BackendError("CANCELLED", "Spectrum export cancelled")

    try:
        check()
        job_id = UUID(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2] else None
        attempt_id = UUID(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3] else None
        if (job_id is None) != (attempt_id is None):
            raise BackendError("EXPORT_INPUT_INVALID", "Conversion attempt required")
        data = read_small(Path(sys.argv[1]), SPECTRUM_EXCHANGE_BYTES)
        source_checksum = digest(data)
        exchange = SpectrumExchange.model_validate_json(data)
        del data
        with target.open("xb") as output:
            created = True
            rows = write_spectrum_csv(
                BoundedSink(output),
                exchange,
                source_checksum,
                check,
                export_job_id=job_id,
                export_attempt_id=attempt_id,
            )
        checksum = hashlib.sha256()
        with target.open("rb") as hashed_output:
            while chunk := hashed_output.read(65_536):
                check()
                checksum.update(chunk)
        published = exchange.metadata.source.output
        assert published is not None
        receipt = SpectrumCSVReceipt(
            export_job_id=job_id,
            export_attempt_id=attempt_id,
            source_exchange_checksum=source_checksum,
            source_receipt_checksum=published.artifact.checksum,
            checksum="sha256:" + checksum.hexdigest(),
            rows=rows,
            byte_length=target.stat().st_size,
        )
        check()
        with outcome.open("x", encoding="utf-8") as output_receipt:
            output_receipt.write(receipt.model_dump_json())
        return 0
    except (ValidationError, OSError, ValueError, IndexError, BackendError) as exc:
        if created:
            target.unlink(missing_ok=True)
        code = exc.code if isinstance(exc, BackendError) else "EXPORT_INPUT_INVALID"
        with outcome.open("x", encoding="utf-8") as output_receipt:
            output_receipt.write(json.dumps({"error_code": code}))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
