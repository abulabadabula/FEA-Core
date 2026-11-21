"""Actual native beam/shell/building fields, bit-exact transport and hostile block inputs."""

import hashlib
import io
import json
import struct
import tracemalloc
from itertools import chain

import numpy as np
import pytest

from fea_backend.application.result_queries.codec import (
    decode_rows,
    encode_rows,
    read_file_rows,
    write_pack,
)
from fea_backend.application.result_queries.indexed import matches, may_match
from fea_backend.domain.queries import ResultProvenance, ResultQuery, ResultSlice
from fea_backend.domain.result_layouts import FieldBlockIndex
from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.local import LocalArtifactStore
from fea_backend.preprocessing.importers import import_document
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.child import OutputWriter
from tests.contracts.test_r06_surfaces import frontend_requests, solve
from tests.evidence import completion_evidence
from tests.r07_cases import document


@pytest.fixture(scope="module")
def native_fields(tmp_path_factory):
    registry = production_registry(("native-connected-3d",))
    models = []
    for kind in ("body", "building"):
        imported = import_document(
            json.dumps(document(kind)).encode(), "frontend-fea3d-workspace-v1"
        )
        assert imported.canonical_model is not None, imported.issues
        models.append(imported.canonical_model)
    requests = frontend_requests(models, registry, tmp_path_factory.mktemp("r08") / "requests.json")
    return [
        solve(registry, model, request)[0] for model, request in zip(models, requests, strict=True)
    ]


def binding(bundle):
    return FieldBlockIndex(
        result_id=bundle.manifest.result_id,
        revision_id=bundle.manifest.revision_id,
        plan_id=bundle.manifest.plan_id,
        attempt_id=bundle.manifest.attempt_id,
        compiled_hash=bundle.normalization.compiled_hash,
        row_count=0,
        blocks=(),
    )


def pack(tmp_path, bundle):
    path = tmp_path / "fields.bin"
    ref, digest, count = write_pack(
        path, iter(bundle.fields), binding(bundle), lambda stream, data: stream.write(data)
    )
    assert digest == "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    return path, ref, count


def test_actual_native_page_fixture_for_cross_language_float64_decoder(native_fields):
    from fea_backend.application.result_queries.codec import MAX_PAGE_BYTES, encode_rows

    bundle = native_fields[1]
    metadata = bundle.normalization
    provenance = ResultProvenance.model_validate(
        metadata.model_dump(include=set(ResultProvenance.model_fields))
    )
    value = ResultSlice(
        result_id=bundle.manifest.result_id,
        quality=bundle.quality,
        provenance=provenance,
        rows=bundle.fields[:200],
        scanned_rows=200,
        next_cursor=None,
    )
    data = encode_rows(
        value.rows,
        page=value.model_dump(mode="json", exclude={"rows"}),
        maximum=MAX_PAGE_BYTES,
        max_rows=1000,
    )
    out = completion_evidence("R08")
    (out / "native-page.bin").write_bytes(data)
    (out / "native-page.json").write_text(value.model_dump_json() + "\n", encoding="utf-8")


@pytest.mark.parametrize("case", [0, 1])
def test_actual_fields_roundtrip_all_metadata_masks_and_float64_bits(native_fields, tmp_path, case):
    bundle = native_fields[case]
    path, ref, count = pack(tmp_path, bundle)
    actual = tuple(read_file_rows(path, ref, count, binding(bundle)))
    assert actual == bundle.fields
    for original, restored in zip(bundle.fields, actual, strict=True):
        for expected, value in zip(original.components, restored.components, strict=True):
            assert (expected is None and value is None) or struct.pack(
                "<d", expected
            ) == struct.pack("<d", value)
    assert any(r.field.startswith("member_") for r in actual)
    assert any(r.field.startswith("shell_") for r in actual)
    assert any(v is None for r in actual for v in r.components)
    if case == 0:
        assert any(r.generated_for_member and r.rigid_reference_node_id for r in actual)


def test_directory_bounds_do_not_drop_actual_matching_rows(native_fields, tmp_path):
    bundle = native_fields[1]
    path, ref, count = pack(tmp_path, bundle)
    from fea_backend.application.result_queries.codec import checksum, read_index

    def read(offset, length, expected):
        with path.open("rb") as stream:
            stream.seek(offset)
            data = stream.read(length)
        assert checksum(data) == expected
        return data

    index = read_index(read, ref, count, path.stat().st_size)
    assert len(index.blocks) > 1
    exemplar = next(r for r in bundle.fields if r.field == "shell_surface_stress")
    filters = [
        ResultQuery(
            field=exemplar.field,
            entity_ids=(exemplar.entity_id,),
            point_indices=(exemplar.point_index,),
            analysis_entity_ids=(exemplar.analysis_entity_id,),
            coordinate_min=exemplar.coordinates,
            coordinate_max=exemplar.coordinates,
        ),
        ResultQuery(field="member_force", station_min=0.0, station_max=0.0),
        ResultQuery(field="nodal_translation", entity_ids=("node:999999",)),
    ]
    for query in filters:
        expected = [r for r in bundle.fields if matches(r, query)]
        candidates = list(
            chain.from_iterable(
                bundle.fields[b.row_start : b.row_start + b.row_count]
                for b in index.blocks
                if may_match(b, query)
            )
        )
        assert [r for r in candidates if matches(r, query)] == expected


@pytest.mark.parametrize(
    "fault", ["truncate", "trailing", "object", "fortran", "shape", "nonfinite", "mask"]
)
def test_hostile_binary_blocks_fail_without_pickle_or_oversized_array(native_fields, fault):
    rows = native_fields[0].fields[:3]
    data = encode_rows(rows)
    length = struct.unpack_from("<I", data)[0]
    prefix = data[: 4 + length]
    stream = io.BytesIO()
    if fault == "object":
        np.lib.format.write_array_header_2_0(
            stream, {"descr": "|O", "fortran_order": False, "shape": (3, 6)}
        )
        data = prefix + stream.getvalue()
    elif fault == "fortran":
        np.lib.format.write_array(stream, np.asfortranarray(np.ones((3, 6))), version=(2, 0))
        data = prefix + stream.getvalue()
    elif fault == "shape":
        np.lib.format.write_array(stream, np.zeros((1, 6)), version=(2, 0))
        data = prefix + stream.getvalue()
    elif fault == "nonfinite":
        data = data[:-8] + struct.pack("<d", float("nan"))
    elif fault == "mask":
        meta = json.loads(data[4 : 4 + length])
        meta["rows"][0]["availability"] = [False]
        encoded = json.dumps(meta).encode()
        data = struct.pack("<I", len(encoded)) + encoded + data[4 + length :]
    elif fault == "trailing":
        data += b"x"
    else:
        data = data[:-1]
    with pytest.raises(BackendError) as failure:
        decode_rows(data)
    assert failure.value.code == "ARTIFACT_CORRUPT"


def test_exact_private_windows_detect_changed_bytes_and_length_without_full_scan(
    native_fields, tmp_path
):
    bundle = native_fields[0]
    path, ref, count = pack(tmp_path, bundle)
    store = LocalArtifactStore(tmp_path / "private")
    key = "/".join(["1" * 32, "2" * 32, "3" * 32, "4" * 32]) + ".bin"
    with path.open("rb") as stream:
        stored = store.put_new(key, stream)
    data = store.read_verified_range(
        key, offset=ref.offset, length=ref.byte_length, expected=stored, checksum=ref.checksum
    )
    assert len(data) == ref.byte_length
    target = store.root / key
    with target.open("r+b") as stream:
        stream.seek(ref.offset)
        stream.write(b"x")
    with pytest.raises(BackendError) as failure:
        store.read_verified_range(
            key, offset=ref.offset, length=ref.byte_length, expected=stored, checksum=ref.checksum
        )
    assert failure.value.code == "ARTIFACT_CORRUPT"

    target.write_bytes(b"truncated")
    with pytest.raises(BackendError) as failure:
        store.read_verified_range(
            key, offset=ref.offset, length=ref.byte_length, expected=stored, checksum=ref.checksum
        )
    assert failure.value.code == "ARTIFACT_CORRUPT"


def test_streaming_storage_budget_uses_actual_native_rows_without_scaling_the_fe_model(
    native_fields, tmp_path
):
    """Storage-only repetition; this is explicitly not a larger engineering solve."""

    bundle = native_fields[0]
    total = 16384
    writer = OutputWriter(67108864)
    expected = hashlib.sha256()

    def rows():
        for i in range(total):
            row = bundle.fields[i % len(bundle.fields)]
            expected.update(
                struct.pack(
                    "<" + "d" * len(row.components),
                    *(value if value is not None else 0 for value in row.components),
                )
            )
            yield row

    path = tmp_path / "streaming.bin"
    tracemalloc.start()
    ref, digest, count = write_pack(path, rows(), binding(bundle), writer.write)
    actual = hashlib.sha256()
    for row in read_file_rows(path, ref, count):
        actual.update(
            struct.pack(
                "<" + "d" * len(row.components),
                *(value if value is not None else 0 for value in row.components),
            )
        )
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert count == total and actual.digest() == expected.digest()
    assert peak < 16777216 and path.stat().st_size == writer.total <= writer.maximum
    report = dict(
        scope="storage-only repetition of verified body-model native rows",
        engineering_model="R07 body; FE node/element counts unchanged",
        rows=total,
        pack_bytes=writer.total,
        index_bytes=ref.byte_length,
        python_auxiliary_peak_bytes=peak,
        python_auxiliary_limit_bytes=16777216,
        output_budget_bytes=writer.maximum,
        checksum=digest,
        bitwise_component_digest=actual.hexdigest(),
        note=(
            "tracemalloc covers Python allocations only; "
            "OS native-child peaks are in production receipts"
        ),
    )
    (completion_evidence("R08") / "storage-budget.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )


@pytest.mark.parametrize(
    "accept,expected",
    [
        ("application/json", False),
        ("application/vnd.fea.result-slice.v1+binary;q=0", False),
        ("application/vnd.fea.result-slice.v1+binary;q=0.5", True),
        ("application/vnd.fea.result-slice.v1+binary;q=0.5, application/json;q=1", False),
        ("application/vnd.fea.result-slice.v1+binary;q=nan", False),
    ],
)
def test_binary_content_negotiation_quality(accept, expected):
    from fea_backend.api.results import wants_binary

    assert wants_binary(accept) is expected


def test_real_native_rows_obey_encoding_and_total_output_limits(native_fields, tmp_path):
    rows = native_fields[0].fields[:3]
    encoded = encode_rows(rows)
    with pytest.raises(BackendError) as failure:
        encode_rows(rows, maximum=len(encoded) - 1)
    assert failure.value.code == "OUTPUT_LIMIT"
    with pytest.raises(BackendError) as failure:
        write_pack(
            tmp_path / "unpublished.bin", rows, binding(native_fields[0]), OutputWriter(128).write
        )
    assert failure.value.code == "OUTPUT_LIMIT"
    assert (tmp_path / "unpublished.bin").stat().st_size <= 128
