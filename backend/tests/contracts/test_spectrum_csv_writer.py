"""Format-only checks on an actual historical native exchange; expected FY is analytic."""

import csv
import io
import json
from pathlib import Path

import pytest

from fea_backend.application.result_queries.export_writer import BoundedSink, encoded
from fea_backend.application.result_queries.spectrum_writer import write_spectrum_csv
from fea_backend.domain.serialization import digest
from fea_backend.domain.spectrum_csv import SpectrumCSVMetadata
from fea_backend.domain.spectrum_exchange import SpectrumExchange
from fea_backend.errors import BackendError

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/native-spectrum-exchange.json"


def test_csv_preserves_all_scalar_channels_and_complete_metadata():
    data = FIXTURE.read_bytes()
    exchange = SpectrumExchange.model_validate_json(data)
    stream = io.BytesIO()
    count = write_spectrum_csv(BoundedSink(stream), exchange, digest(data), lambda: None)
    records = list(csv.DictReader(io.StringIO(stream.getvalue().decode(), newline="")))
    parts = [
        json.loads(row["metadata_json"]) for row in records if row["record_type"] == "metadata"
    ]
    assert [part["part"] for part in parts] == list(range(parts[0]["parts"]))
    metadata = SpectrumCSVMetadata.model_validate_json("".join(p["text"] for p in parts))
    assert metadata.source == exchange.metadata and metadata.frozen == exchange.receipt.frozen
    assert metadata.source_exchange_checksum == digest(data)
    assert not metadata.simultaneous_signed_vector and metadata.dtype == "float64"
    assert metadata.quality == exchange.receipt.quality
    assert metadata.modal_quality == exchange.receipt.modal_quality
    peaks = [row for row in records if row["record_type"] == "peak"]
    result = exchange.receipt.raw.result
    assert count == len(peaks) == len(result.channels)
    for i, row in enumerate(peaks):
        decoded = {
            key: json.loads(value)
            for key, value in row.items()
            if key not in {"record_type", "metadata_json"}
        }
        assert decoded["index"] == i
        assert decoded["entity_id"] == result.channels[i].entity_id
        assert decoded["analysis_entity_id"] == result.channels[i].analysis_entity_id
        assert decoded["unit"] == result.channels[i].unit
        assert decoded["peak"] == result.peaks[i]
        assert decoded["directional_peaks"] == [d.peaks[i] for d in result.directions]
    fy = next(
        row
        for row in peaks
        if json.loads(row["field"]) == "support_resultant" and json.loads(row["component"]) == "FY"
    )
    assert json.loads(fy["peak"]) == pytest.approx(1000 * 2, rel=1e-10)
    assert json.loads(fy["unit"]) == "N"
    assert [d.direction for d in metadata.directions] == [d.direction for d in result.directions]
    assert [d.mass_ratio for d in metadata.directions] == [d.mass_ratio for d in result.directions]


def test_csv_refuses_row_and_byte_limits_without_silent_truncation():
    data = FIXTURE.read_bytes()
    exchange = SpectrumExchange.model_validate_json(data)
    with pytest.raises(BackendError, match="row budget") as error:
        write_spectrum_csv(
            BoundedSink(io.BytesIO()), exchange, digest(data), lambda: None, max_rows=1
        )
    assert error.value.code == "EXPORT_ROW_LIMIT"
    with pytest.raises(BackendError) as error:
        write_spectrum_csv(
            BoundedSink(io.BytesIO(), max_bytes=10), exchange, digest(data), lambda: None
        )
    assert error.value.code == "EXPORT_BYTE_LIMIT"


def test_csv_checks_cancellation_while_writing_metadata():
    data = FIXTURE.read_bytes()
    calls = 0

    def check():
        nonlocal calls
        calls += 1
        if calls > 2:
            raise BackendError("CANCELLED", "test cancellation")

    with pytest.raises(BackendError) as error:
        write_spectrum_csv(
            BoundedSink(io.BytesIO()),
            SpectrumExchange.model_validate_json(data),
            digest(data),
            check,
        )
    assert error.value.code == "CANCELLED"


@pytest.mark.parametrize(
    "value", ["=1+1", "+cmd", "-2+3", "@SUM(1)", "tabs\tand\nlines", "1.2345678901234567"]
)
def test_csv_text_cells_are_json_encoded_without_formula_prefix(value):
    cell = encoded(value)
    assert cell[0] == '"' and json.loads(cell) == value
