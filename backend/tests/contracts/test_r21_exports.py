"""Lossless typed CSV/JSON, empty scopes, cancellation and explicit byte budgets."""

import csv
import io
import json

import pytest
from pydantic import ValidationError

from fea_backend.application.result_queries.export_writer import BoundedSink, write_exchange
from fea_backend.domain.contracts import ResultField
from fea_backend.domain.queries import ExportRequest
from fea_backend.errors import BackendError


def sample():
    return ResultField(
        field="nodal_translation",
        unit="m",
        coordinate_system="global",
        location="node",
        entity_id="node:1",
        case_id="case:1",
        components=(0.10000000000000002, None, -1.2345678901234567e-250),
        component_names=("UX", "UY", "UZ"),
        availability=(True, False, True),
    )


@pytest.mark.parametrize("format", ["csv", "json"])
@pytest.mark.parametrize("count", [0, 1, 1010])
def test_lossless_streamed_exchange(format, count):
    stream = io.BytesIO()
    row = sample()
    assert (
        write_exchange(
            BoundedSink(stream),
            format,
            {"sentinel": "<unsafe>"},
            (row for _ in range(count)),
            lambda: None,
        )
        == count
    )
    if format == "json":
        document = json.loads(stream.getvalue())
        assert document["row_count"] == count
        metadata, values = document["metadata"], document["rows"]
    else:
        records = list(csv.DictReader(io.StringIO(stream.getvalue().decode(), newline="")))
        chunks = [
            json.loads(row["metadata_json"]) for row in records if row["record_type"] == "metadata"
        ]
        assert [c["part"] for c in chunks] == list(range(chunks[0]["parts"]))
        metadata = json.loads("".join(c["text"] for c in chunks))
        values = [
            {key: json.loads(value[key]) for key in ResultField.model_fields}
            for value in records
            if value["record_type"] == "field"
        ]
        # Typed string cells remain distinct from the null/number/array cells.
        if count:
            assert records[1]["entity_id"] == '"node:1"'
    assert metadata == {"sentinel": "<unsafe>"}
    for value in values:
        assert ResultField.model_validate(value) == row
        assert float(value["components"][0]).hex() == row.components[0].hex()


@pytest.mark.parametrize("format", ["csv", "json"])
def test_bound_and_cancellation(format):
    stream = io.BytesIO()
    with pytest.raises(BackendError, match="byte budget"):
        write_exchange(
            BoundedSink(stream, 2000), format, {}, (sample() for _ in range(100)), lambda: None
        )
    assert len(stream.getvalue()) <= 2000

    def cancelled():
        raise BackendError("CANCELLED", "cancelled")

    with pytest.raises(BackendError, match="cancelled"):
        write_exchange(BoundedSink(io.BytesIO()), format, {}, [sample()], cancelled)


def test_explicit_export_scope():
    for payload in (
        {"format": "npz", "query": {"field": "member_force"}},
        {"format": "json", "query": {"field": "member_force", "cursor": "continuation"}},
        {"format": "json", "query": {"field": "member_force"}, "user_id": "forged"},
    ):
        with pytest.raises(ValidationError):
            ExportRequest.model_validate(payload)


def test_large_csv_metadata_uses_standard_parser_cell_bounds():
    stream = io.BytesIO()
    metadata = {"quality_source": '"' * 140_000}
    write_exchange(BoundedSink(stream), "csv", metadata, [sample()], lambda: None)
    records = list(csv.DictReader(io.StringIO(stream.getvalue().decode(), newline="")))
    chunks = [
        json.loads(row["metadata_json"]) for row in records if row["record_type"] == "metadata"
    ]
    assert len(chunks) > 1
    assert max(len(c["text"]) for c in chunks) <= 4096
    assert json.loads("".join(c["text"] for c in chunks)) == metadata
