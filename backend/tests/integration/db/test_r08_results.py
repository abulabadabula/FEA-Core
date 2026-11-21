"""Real PostgreSQL/native child -> indexed publication -> JSON/binary/private range."""

import hashlib
import json
import struct
from datetime import UTC, datetime

import pytest
from sqlalchemy import select, update

from fea_backend.application.result_queries.codec import BINARY_MEDIA, decode_rows
from fea_backend.domain.execution import PublishedResult
from fea_backend.domain.models import CanonicalModel
from fea_backend.infrastructure.db.mappings import ArtifactRow, CredentialRow
from fea_backend.infrastructure.identity.tokens import token_digest
from fea_backend.solvers.registry import production_registry
from tests.contracts.test_r06_surfaces import frontend_requests, solve
from tests.integration.db.r05_support import submit
from tests.integration.db.r06_support import save_source as save_surface
from tests.integration.db.r07_support import review, save_source
from tests.integration.db.test_http_jobs import completed as completed
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_http_jobs import save as save_canonical

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.fixture(scope="session")
def registry():
    return production_registry(("native-2d", "native-shell-3d", "native-connected-3d"))


def source(http, pipeline, kind, cantilever):
    if kind == "beam2d":
        prefix, revision = save_canonical(http, pipeline, cantilever)
        frozen = http[0].get(prefix + f"/revisions/{revision}", headers=http[1][0]).json()
        return prefix, frozen
    if kind == "shell-thick":
        return save_surface(http, pipeline, kind)
    return save_source(http, pipeline, kind)


@pytest.mark.parametrize("kind", ["beam2d", "shell-thick", "body", "building"])
def test_r08_real_native_fields_equal_json_binary_chunks_and_immutable_versions(
    http, pipeline, registry, tmp_path, cantilever, kind, monkeypatch
):
    prefix, frozen = source(http, pipeline, kind, cantilever)
    response = review(http, prefix, frozen, registry, tmp_path)
    assert response.status_code == 201, response.text
    plan = response.json()["plan"]
    submitted, _ = submit(http, prefix, plan, "r08-" + kind)
    result = http[2].tick()
    assert isinstance(result, PublishedResult), result
    assert result.fields_encoding == "fea-indexed-npy/1" and result.header.fields_index is not None
    base = prefix + f"/results/{result.result_id}"
    model = CanonicalModel.model_validate(frozen["canonical_model"])
    request = frontend_requests([model], registry, tmp_path / "independent-ts-request.json")[0]
    expected = solve(registry, model, request)[0].fields
    directory = http[0].get(base + "/chunks", headers=http[1][0])
    assert directory.status_code == 200, directory.text
    layout = directory.json()
    assert layout["artifact"]["artifact_id"] == str(result.fields_artifact.artifact_id)
    assert layout["index"]["row_count"] == len(expected)
    chunk_rows = []
    for i, block in enumerate(layout["index"]["blocks"]):
        response = http[0].get(base + f"/chunks/{i}", headers=http[1][0])
        assert response.status_code == 200, response.text
        assert (
            response.headers["X-Content-SHA256"]
            == block["checksum"]
            == "sha256:" + hashlib.sha256(response.content).hexdigest()
        )
        rows, page = decode_rows(response.content)
        assert page is None
        chunk_rows.extend(rows)
    assert tuple(chunk_rows) == expected
    observations = []
    for field in sorted({r.field for r in expected}):
        wanted = [r for r in expected if r.field == field]
        received = []
        cursor = None
        page_count = 0
        json_bytes = binary_bytes = 0
        while True:
            query = dict(
                field=field, limit=3 if kind in ("beam2d", "shell-thick") else 127, cursor=cursor
            )
            normal = http[0].post(base + "/queries", headers=http[1][0], json=query)
            binary = http[0].post(
                base + "/queries", headers={**http[1][0], "Accept": BINARY_MEDIA}, json=query
            )
            assert normal.status_code == binary.status_code == 200, (normal.text, binary.text)
            rows, page = decode_rows(binary.content, maximum=524288, max_rows=1000)
            assert page is not None
            assert {**page, "rows": [r.model_dump(mode="json") for r in rows]} == normal.json()
            assert len(binary.content) <= 524288
            json_bytes += len(normal.content)
            binary_bytes += len(binary.content)
            assert binary.headers["ETag"] != normal.headers["ETag"]
            repeated = http[0].post(
                base + "/queries",
                headers={
                    **http[1][0],
                    "Accept": BINARY_MEDIA,
                    "If-None-Match": binary.headers["ETag"],
                },
                json=query,
            )
            assert repeated.status_code == 304 and not repeated.content
            received.extend(rows)
            page_count += 1
            cursor = page["next_cursor"]
            if cursor is None:
                break
            assert page_count < 3000
        assert received == wanted
        for a, b in zip(received, wanted, strict=True):
            for value, original in zip(a.components, b.components, strict=True):
                if original is None:
                    assert value is None
                else:
                    assert struct.pack("<d", value) == struct.pack("<d", original)
        observations.append(
            dict(
                field=field,
                rows=len(wanted),
                pages=page_count,
                json_bytes=json_bytes,
                binary_bytes=binary_bytes,
            )
        )
    # Exact source/FE ID and inclusive coordinate/point boundaries; count actual storage windows.
    exemplar = next((row for row in expected if row.field == "shell_surface_stress"), expected[0])
    narrow = dict(
        field=exemplar.field,
        entity_ids=[exemplar.entity_id],
        case_ids=[exemplar.case_id],
        limit=1000,
    )
    if exemplar.analysis_entity_id:
        narrow["analysis_entity_ids"] = [exemplar.analysis_entity_id]
    if exemplar.mesh_cell_id:
        narrow["mesh_cell_ids"] = [exemplar.mesh_cell_id]
    if exemplar.point_index is not None:
        narrow["point_indices"] = [exemplar.point_index]
    if exemplar.coordinates is not None:
        narrow["coordinate_min"] = narrow["coordinate_max"] = list(exemplar.coordinates)
    wanted_narrow = [
        row
        for row in expected
        if row.field == exemplar.field
        and row.entity_id == exemplar.entity_id
        and row.case_id == exemplar.case_id
        and (
            not exemplar.analysis_entity_id or row.analysis_entity_id == exemplar.analysis_entity_id
        )
        and (not exemplar.mesh_cell_id or row.mesh_cell_id == exemplar.mesh_cell_id)
        and (exemplar.point_index is None or row.point_index == exemplar.point_index)
        and (exemplar.coordinates is None or row.coordinates == exemplar.coordinates)
    ]
    windows = []
    store = http[2].artifacts.store
    original_read = store.read_verified_range

    def measured_read(*args, **kwargs):
        data = original_read(*args, **kwargs)
        windows.append(dict(offset=kwargs["offset"], bytes=len(data)))
        return data

    with monkeypatch.context() as context:
        context.setattr(store, "read_verified_range", measured_read)
        narrow_response = http[0].post(base + "/queries", headers=http[1][0], json=narrow)
    assert narrow_response.status_code == 200, narrow_response.text
    assert narrow_response.json()["rows"] == [row.model_dump(mode="json") for row in wanted_narrow]
    if kind == "building":
        assert sum(window["bytes"] for window in windows) < result.fields_artifact.byte_length
    download = prefix + f"/artifacts/{result.fields_artifact.artifact_id}/download"
    index = result.header.fields_index
    partial = http[0].get(
        download,
        headers={
            **http[1][0],
            "Range": f"bytes={index.offset}-{index.offset + index.byte_length - 1}",
        },
    )

    assert (
        partial.status_code == 206
        and "sha256:" + hashlib.sha256(partial.content).hexdigest() == index.checksum
    )
    assert http[0].get(base + "/chunks", headers=http[1][2]).status_code == 404
    empty_response = http[0].post(
        base + "/queries",
        headers={**http[1][0], "Accept": BINARY_MEDIA},
        json={"field": "nodal_translation", "entity_ids": ["absent-source-node"]},
    )
    assert empty_response.status_code == 200
    empty_rows, empty_page = decode_rows(empty_response.content, maximum=524288, max_rows=1000)
    assert empty_rows == () and empty_page["next_cursor"] is None
    assert (
        http[0].get(base + "/summary", headers=http[1][0]).json()["revision_id"]
        == frozen["metadata"]["revision_id"]
    )
    from tests.evidence import completion_evidence

    (completion_evidence("R08") / f"production-{kind}-{result.job_id}.json").write_text(
        json.dumps(
            dict(
                kind=kind,
                encoding=result.fields_encoding,
                job_id=str(result.job_id),
                result_id=str(result.result_id),
                quality=result.quality,
                field_rows=len(expected),
                blocks=len(layout["index"]["blocks"]),
                pack_bytes=result.fields_artifact.byte_length,
                measurements=result.measurements.model_dump(mode="json"),
                fields=observations,
                narrow_query=dict(
                    filter=narrow,
                    rows=len(wanted_narrow),
                    windows=windows,
                    response_bytes=len(narrow_response.content),
                ),
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize("fault", ["block", "truncate", "directory"])
def test_r08_corruption_fails_before_any_binary_response(http, completed, admin_engine, fault):
    prefix, _, result = completed
    with admin_engine.connect() as conn:
        key = conn.scalar(
            select(ArtifactRow.storage_key).where(
                ArtifactRow.id == result.fields_artifact.artifact_id
            )
        )
    path = http[2].artifacts.store.root / key
    if fault == "truncate":
        with path.open("r+b") as stream:
            stream.truncate(path.stat().st_size - 1)
    else:
        offset = 64 if fault == "block" else result.header.fields_index.offset
        with path.open("r+b") as stream:
            stream.seek(offset)
            original = stream.read(1)
            stream.seek(offset)
            stream.write(bytes([original[0] ^ 1]))
    base = prefix + f"/results/{result.result_id}"
    response = http[0].get(base + "/chunks/0", headers=http[1][0])
    assert response.status_code == 503 and response.json()["code"] == "ARTIFACT_CORRUPT"
    response = http[0].post(
        base + "/queries",
        headers={**http[1][0], "Accept": BINARY_MEDIA},
        json={"field": "nodal_translation"},
    )
    assert response.status_code == 503 and response.json()["code"] == "ARTIFACT_CORRUPT"
    assert response.headers["content-type"].startswith("application/json")


@pytest.mark.parametrize("during_read", [False, True])
def test_r08_revocation_blocks_cached_and_inflight_binary_pages(
    http, completed, admin_engine, monkeypatch, during_read
):
    prefix, _, result = completed
    endpoint = prefix + f"/results/{result.result_id}/queries"
    headers = {**http[1][0], "Accept": BINARY_MEDIA}
    query = {"field": "nodal_translation"}
    initial = http[0].post(endpoint, headers=headers, json=query)
    assert initial.status_code == 200

    def revoke():
        with admin_engine.begin() as conn:
            conn.execute(
                update(CredentialRow)
                .where(
                    CredentialRow.token_hash
                    == token_digest(headers["Authorization"].removeprefix("Bearer "))
                )
                .values(revoked_at=datetime.now(UTC))
            )

    if during_read:
        store = http[2].artifacts.store
        original = store.read_verified_range

        def read_then_revoke(*args, **kwargs):
            value = original(*args, **kwargs)
            revoke()
            return value

        monkeypatch.setattr(store, "read_verified_range", read_then_revoke)
        response = http[0].post(endpoint, headers=headers, json=query)
    else:
        revoke()
        response = http[0].post(
            endpoint, headers={**headers, "If-None-Match": initial.headers["ETag"]}, json=query
        )
    assert response.status_code == (404 if during_read else 401), response.text
    assert response.headers["content-type"].startswith("application/json")


def test_r08_legacy_actual_native_fields_still_query_json_and_binary(
    http, pipeline, cantilever, monkeypatch
):
    """Serialize verified real native output in its historical on-disk representation."""
    from fea_backend.application.result_queries.codec import read_file_rows
    from fea_backend.workers.runner import worker as worker_module

    original = worker_module.execute

    def historical_format(context, directory, *args, **kwargs):
        header, measurements = original(context, directory, *args, **kwargs)
        output = directory / "output"
        fields = output / "fields.jsonl"
        with fields.open("xb") as stream:
            for row in read_file_rows(
                output / "fields.bin", header.fields_index, header.field_rows
            ):
                stream.write(row.model_dump_json().encode() + b"\n")
        header = header.model_copy(
            update={
                "fields_encoding": "jsonl/fea-result-field/1",
                "fields_index": None,
                "fields_checksum": "sha256:" + hashlib.sha256(fields.read_bytes()).hexdigest(),
            }
        )
        return header, measurements

    monkeypatch.setattr(worker_module, "execute", historical_format)
    prefix, revision = save_canonical(http, pipeline, cantilever)
    from tests.integration.db.test_http_jobs import plan_and_submit

    plan_and_submit(http, prefix, revision)
    result = http[2].tick()
    assert (
        isinstance(result, PublishedResult) and result.fields_encoding == "jsonl/fea-result-field/1"
    )
    base = prefix + f"/results/{result.result_id}"
    normal = http[0].post(
        base + "/queries", headers=http[1][0], json={"field": "nodal_translation"}
    )
    binary = http[0].post(
        base + "/queries",
        headers={**http[1][0], "Accept": BINARY_MEDIA},
        json={"field": "nodal_translation"},
    )
    assert normal.status_code == binary.status_code == 200
    rows, page = decode_rows(binary.content, maximum=524288, max_rows=1000)
    assert {**page, "rows": [row.model_dump(mode="json") for row in rows]} == normal.json()
    assert (
        http[0].get(base + "/chunks", headers=http[1][0]).json()["code"]
        == "RESULT_LAYOUT_UNSUPPORTED"
    )
    historical = result.model_dump(mode="json")
    del historical["fields_encoding"]
    del historical["header"]["fields_encoding"]
    historical["header"].pop("fields_index", None)
    assert PublishedResult.model_validate(historical).fields_encoding == "jsonl/fea-result-field/1"
