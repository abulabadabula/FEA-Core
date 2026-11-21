"""Real mixed HTTP plan -> installed isolated Worker -> shared private field queries."""

import json

import pytest

from fea_backend.domain.contracts import RawResult
from fea_backend.domain.execution import PublishedResult
from fea_backend.domain.models import CanonicalModel
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_native_plans import revision_bytes
from tests.integration.db.test_plane_production import http as http
from tests.integration.db.test_plane_production import registry as registry
from tests.integration.db.test_preprocessing import pipeline as pipeline
from tests.numerical.plane2d.test_mixed_production import OUTPUTS, SETTINGS
from tests.numerical.plane2d.test_mixed_quality import cantilever, parallel
from tests.numerical.plane2d.test_production import plan_input

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize(
    "case",
    [
        "cst-frame-stress",
        "q4-frame-strain",
        "cst-truss-strain",
        "q4-truss-stress",
        "single-release",
        "double-release",
    ],
)
def test_real_mixed_worker_publication_member_point_queries_and_masks(
    http, pipeline, admin_engine, tmp_path, case
):
    client, headers, worker, _ = http
    released = case.endswith("release")
    if released:
        value = cantilever(released=True, both=case == "double-release")
    else:
        topology, kind, mode = case.split("-")
        value = parallel(topology, "plane-" + mode, kind + "2d")
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(value["model"]).model_dump(mode="json")
    )
    before = revision_bytes(admin_engine, revision)
    request = plan_input(SETTINGS, OUTPUTS).model_dump(mode="json")
    created = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=request),
    )
    assert created.status_code == 201, created.text
    plan = created.json()["plan"]
    assert plan["execution"]["rule_id"] == "native-mixed-plane-linear/1"
    submitted = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "mixed-" + case},
        json=dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"]),
    )
    assert submitted.status_code == 202, submitted.text
    result = worker.tick()
    assert isinstance(result, PublishedResult), result
    assert result.quality == "passed" and result.measurements.exit_code == 0
    overview = client.get(submitted.headers["Location"] + "/result", headers=headers[0])
    assert overview.status_code == 200, overview.text
    summary = overview.json()
    assert (
        summary["summary"]["extrema_basis"]
        == "member_polynomial_candidates_and_raw_integration_points"
    )
    assert not summary["quality_report"]["design_code_checked"]
    base = prefix + f"/results/{result.result_id}"
    rows, cursor = [], None
    for _ in range(30):
        query = dict(field="member_force", components=["N"], limit=1)
        if cursor:
            query["cursor"] = cursor
        response = client.post(base + "/queries", headers=headers[0], json=query)
        assert response.status_code == 200, response.text
        payload = response.json()
        rows.extend(payload["rows"])
        cursor = payload["next_cursor"]
        if cursor is None:
            break
    assert cursor is None and len(rows) >= 5
    assert all(r["station"] is not None and r["subelement_id"] is not None for r in rows)
    if not released:
        assert all(
            r["components"][0] == pytest.approx(10.92 if "strain" in case else 12) for r in rows
        )
    points = client.post(
        base + "/queries",
        headers=headers[0],
        json=dict(field="plane_stress", components=["SXX", "SZZ"]),
    )
    assert points.status_code == 200, points.text
    assert len(points.json()["rows"]) == (2 if case.startswith("cst") else 4)
    assert all(
        r["point_index"] is not None and r["integration_measure"] > 0 for r in points.json()["rows"]
    )
    rotations = client.post(
        base + "/queries", headers=headers[0], json=dict(field="nodal_rotation")
    )
    assert rotations.status_code == 200, rotations.text
    active = {r["entity_id"] for r in rotations.json()["rows"] if r["availability"][2]}
    expected = {"n:1:1", "tip"} if released else set() if "truss" in case else {"n:0:0", "n:1:0"}
    assert active == expected
    if released:
        displacement = client.post(
            base + "/queries",
            headers=headers[0],
            json=dict(field="member_displacement", components=["dy"]),
        )
        midpoint = next(
            r for r in displacement.json()["rows"] if r["station"] == pytest.approx(0.5, abs=1e-12)
        )
        expected_v = -1000 / (200e9 * 1e-5) * (5 / 384 if case == "double-release" else 1 / 192)
        assert midpoint["components"][0] == pytest.approx(expected_v)
    assert client.post(base + "/queries", json=dict(field="member_force")).status_code == 401
    assert client.get(base + "/summary", headers=headers[2]).status_code == 404
    raw_response = client.get(
        prefix + f"/artifacts/{result.raw_artifact.artifact_id}/download", headers=headers[0]
    )
    assert raw_response.status_code == 200
    raw = RawResult.model_validate_json(raw_response.content)
    assert raw.plane_data.plan_id == result.plan_id and raw.attempt_id == result.attempt_id
    assert len(raw.plane_data.result.members[0].cases[0].samples) == 5
    assert revision_bytes(admin_engine, revision) == before
    (tmp_path / f"mixed-production-{case}.json").write_text(
        json.dumps(
            dict(
                case=case,
                revision_id=str(result.revision_id),
                plan_id=str(result.plan_id),
                attempt_id=str(result.attempt_id),
                quality=result.quality,
                provenance=summary["provenance"],
                field_rows=result.header.field_rows,
                member_rows=len(rows),
                point_rows=len(points.json()["rows"]),
                child_exit_code=result.measurements.exit_code,
                active_rotations=sorted(active),
                unauthorized_rejected=True,
                foreign_tenant_rejected=True,
                immutable_revision_unchanged=True,
                raw_artifact_checksum=result.raw_artifact.checksum,
                fields_artifact_checksum=result.fields_artifact.checksum,
            ),
            indent=2,
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize("feature", ["combination", "envelope"])
def test_mixed_unknown_postprocessing_reference_cannot_publish(http, pipeline, feature):
    client, headers, worker, _ = http
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(parallel()["model"]).model_dump(mode="json")
    )
    request = plan_input(SETTINGS, OUTPUTS).model_dump(mode="json")
    request["settings"]["postprocessing"][
        "combinations" if feature == "combination" else "envelopes"
    ] = [
        dict(id="extra", terms=[dict(case_id="unknown", factor=2)])
        if feature == "combination"
        else dict(id="extra", case_ids=["unknown"])
    ]
    response = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=request),
    )
    assert response.status_code == 201, response.text
    plan = response.json()["plan"]
    submitted = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "unknown-" + feature},
        json=dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"]),
    )
    assert submitted.status_code == 202, submitted.text
    failed = worker.tick()
    assert failed.state == "failed", failed
    assert (
        client.get(submitted.headers["Location"] + "/result", headers=headers[0]).status_code == 404
    )
