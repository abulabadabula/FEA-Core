"""Real frozen plans, installed child publication and bounded authenticated envelope queries."""

import json

import pytest

from fea_backend.domain.contracts import RawResult
from fea_backend.domain.execution import PublishedResult
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.queries import EnvelopeQuery, EnvelopeSlice
from fea_backend.sdk import FEAClient
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_native_plans import revision_bytes
from tests.integration.db.test_plane_production import http as http
from tests.integration.db.test_plane_production import registry as registry
from tests.integration.db.test_preprocessing import pipeline as pipeline
from tests.numerical.plane2d.test_derived import definitions, document
from tests.numerical.plane2d.test_mixed_production import OUTPUTS
from tests.numerical.plane2d.test_production import OUTPUTS as PURE_OUTPUTS
from tests.numerical.plane2d.test_production import plan_input

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize(
    "case",
    [
        "cst-pure-stress",
        "q4-pure-strain",
        "cst-frame-stress",
        "q4-truss-strain",
        "single-release",
        "double-release",
    ],
)
def test_real_derived_plane_publication_and_bounded_envelope_queries(
    http, pipeline, admin_engine, tmp_path, case
):
    client, headers, worker, _ = http
    release = ""
    if case.endswith("release"):
        topology, mode, kind = "q4", "plane-stress", "frame2d"
        release = "one" if case == "single-release" else "both"
    else:
        topology, kind, mode = case.split("-")
        mode = "plane-" + mode
        kind = "" if kind == "pure" else kind + "2d"
    canonical = CanonicalModel.model_validate(document(topology, mode, kind, release))
    prefix, revision = save(http, pipeline, canonical.model_dump(mode="json"))
    before = revision_bytes(admin_engine, revision)
    request = plan_input(
        dict(solver_options=[dict(name="member_stations", value=5)], postprocessing=definitions()),
        OUTPUTS if kind else PURE_OUTPUTS,
        cases=("case:1", "case:2"),
    ).model_dump(mode="json")
    created = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=request),
    )
    assert created.status_code == 201, created.text
    plan = created.json()["plan"]
    submitted = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "derived-" + case},
        json=dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"]),
    )
    assert submitted.status_code == 202, submitted.text
    published = worker.tick()
    assert isinstance(published, PublishedResult), published
    assert published.quality == "passed" and published.measurements.exit_code == 0
    base = prefix + f"/results/{published.result_id}"
    summary = client.get(base + "/summary", headers=headers[0])
    assert summary.status_code == 200, summary.text
    assert summary.json()["summary"]["case_ids"] == ["case:1", "case:2", "post", "nested", "zero"]
    tensor = client.post(
        base + "/queries",
        headers=headers[0],
        json=dict(field="plane_stress", case_ids=["post"], components=["SXX", "SZZ"]),
    )
    assert tensor.status_code == 200, tensor.text
    assert all(
        r["basis"] == "linear_combination_at_integration_points_global_XY"
        for r in tensor.json()["rows"]
    )
    assert all(
        r["components"]
        == pytest.approx(
            [0, 0] if release else [4800, 1440 if mode == "plane-strain" else 0], abs=1e-7
        )
        for r in tensor.json()["rows"]
    )
    rows = []
    cursor = None
    first_cursor = None
    for _ in range(200):
        query = dict(envelope_id="env", field="plane_stress", components=["SXX"], limit=1)
        if cursor is not None:
            query["cursor"] = cursor
        response = client.post(base + "/envelope-queries", headers=headers[0], json=query)
        assert response.status_code == 200, response.text
        page = EnvelopeSlice.model_validate(response.json())
        assert (
            response.headers["Cache-Control"] == "private, no-store" and page.scanned_rows <= 5000
        )
        rows.extend(page.rows)
        cursor = page.next_cursor
        if first_cursor is None:
            first_cursor = cursor
        if cursor is None:
            break
    assert cursor is None and len(rows) == (2 if topology == "cst" else 4)
    assert len({(r.entity_id, r.point_index, r.natural_coordinates) for r in rows}) == len(rows)
    for r in rows:
        assert (
            r.coordinates is not None
            and r.minimum.point_index == r.point_index == r.maximum.point_index
        )
        assert r.minimum.value == pytest.approx(0 if release else -2400, abs=1e-7)
        assert r.maximum.value == pytest.approx(0 if release else 4800, abs=1e-7)
    # Real service/database/result through the TestClient ASGI transport, no fake response.
    with FEAClient(
        "http://127.0.0.1",
        headers[0]["Authorization"].split(" ", 1)[1],
        transport=client._transport,
    ) as sdk:
        sdk_rows = list(
            sdk.query_envelopes(
                pipeline[3][0].project_id,
                published.result_id,
                EnvelopeQuery(
                    envelope_id="env", field="plane_stress", components=("SXX",), limit=1
                ),
            )
        )
    assert sdk_rows == rows
    assert first_cursor is not None
    replay = client.post(
        base + "/envelope-queries",
        headers=headers[0],
        json=dict(envelope_id="env", field="plane_stress", components=["SYY"], cursor=first_cursor),
    )
    assert replay.status_code == 422 and replay.json()["code"] == "CURSOR_INVALID"
    assert client.post(base + "/envelope-queries", json=dict(envelope_id="env")).status_code == 401
    assert (
        client.post(
            base + "/envelope-queries", headers=headers[2], json=dict(envelope_id="env")
        ).status_code
        == 404
    )
    assert (
        client.post(
            base + "/envelope-queries", headers=headers[0], json=dict(envelope_id="env", limit=501)
        ).status_code
        == 422
    )
    raw_response = client.get(
        prefix + f"/artifacts/{published.raw_artifact.artifact_id}/download", headers=headers[0]
    )
    raw = RawResult.model_validate_json(raw_response.content)
    assert tuple(c.case_id for c in raw.plane_data.result.cases) == ("case:1", "case:2")
    assert revision_bytes(admin_engine, revision) == before
    (tmp_path / f"plane-derived-{case}.json").write_text(
        json.dumps(
            dict(
                case=case,
                quality=published.quality,
                revision_id=str(published.revision_id),
                plan_id=str(published.plan_id),
                attempt_id=str(published.attempt_id),
                field_rows=published.header.field_rows,
                child_exit_code=published.measurements.exit_code,
                provenance=summary.json()["provenance"],
                tensor_rows=len(tensor.json()["rows"]),
                envelope_point_rows=len(rows),
                raw_case_ids=[c.case_id for c in raw.plane_data.result.cases],
                sdk_envelope_pages=True,
                sdk_transport="ASGI TestClient against actual DB/installed child result",
                cursor_query_replay_rejected=True,
                unauthorized_rejected=True,
                foreign_tenant_rejected=True,
                immutable_revision_unchanged=True,
                raw_artifact_checksum=published.raw_artifact.checksum,
                fields_artifact_checksum=published.fields_artifact.checksum,
            ),
            indent=2,
        ),
        encoding="utf-8",
    )
