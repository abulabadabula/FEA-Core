"""Building fields through the real PostgreSQL/HTTP/isolated Worker result store."""

import pytest

from fea_backend.domain.building_results import PIER_FIELDS, STORY_FIELDS
from fea_backend.domain.execution import PublishedResult
from fea_backend.domain.models import CanonicalModel
from fea_backend.solvers.native.connected3d.adapter import ENGINE
from fea_backend.solvers.native.connected3d.building_benchmarks import benchmark
from fea_backend.solvers.native.connected3d.verification import POLICY
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_native_plans import revision_bytes
from tests.integration.db.test_preprocessing import pipeline as pipeline
from tests.integration.db.test_spatial_connections_production import http as http
from tests.integration.db.test_spatial_connections_production import registry as registry

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize("mode", ("columns", "frame-wall", "rigid-gravity"))
def test_building_publication_query_projection_and_provenance(http, pipeline, admin_engine, mode):
    client, headers, worker, _ = http
    source = CanonicalModel.model_validate(benchmark(mode))
    prefix, revision = save(http, pipeline, source.model_dump(mode="json"))
    before = revision_bytes(admin_engine, revision)
    response = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(
            revision_id=revision,
            request=dict(
                analysis=dict(
                    kind="linear_static",
                    case_ids=["case:1"],
                    output_fields=STORY_FIELDS + (PIER_FIELDS if source.building.piers else ()),
                    wall_time_seconds=60,
                    memory_mib=512,
                ),
                solver=dict(mode="auto", allowed_engines=[ENGINE]),
                settings=dict(compiler=POLICY.model_dump(mode="json"), postprocessing={}),
            ),
        ),
    )
    assert response.status_code == 201, response.text
    plan = response.json()["plan"]
    request = dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"])
    auth = {**headers[0], "Idempotency-Key": "building-" + mode}
    job = client.post(prefix + "/analysis-jobs", headers=auth, json=request)
    assert job.status_code == 202, job.text
    assert (
        client.post(prefix + "/analysis-jobs", headers=auth, json=request).json()["job_id"]
        == job.json()["job_id"]
    )
    result = worker.tick()
    assert isinstance(result, PublishedResult), result
    assert result.quality == "passed" and result.measurements.exit_code == 0
    base = prefix + f"/results/{result.result_id}"
    for field, component in (
        ("story_force", "FX"),
        ("story_max_drift_ratio", "DX"),
        ("story_drift_ratio", "DY"),
    ):
        queried = client.post(
            base + "/queries",
            headers=headers[0],
            json=dict(field=field, entity_ids=["story2"], components=[component], limit=100),
        )
        assert queried.status_code == 200, queried.text
        rows = queried.json()["rows"]
        assert rows
        assert all(
            r["component_names"] == [component] and r["building_location"]["story_id"] == "story2"
            for r in rows
        )
        if field == "story_max_drift_ratio":
            assert all(r["co_occurring_vector"] is False for r in rows)
            assert all(
                next(c for c in r["building_controls"] if c["component"] == component)["location"][
                    "top_node_id"
                ].endswith("_2")
                for r in rows
            )
        elif "drift" in field:
            assert all(r["building_location"]["top_node_id"].endswith("_2") for r in rows)
    if source.building.piers:
        queried = client.post(
            base + "/queries",
            headers=headers[0],
            json=dict(field="pier_moment", entity_ids=["pierX_1"], components=["MY"], limit=100),
        )
        assert queried.status_code == 200, queried.text
        assert {r["building_location"]["interface"] for r in queried.json()["rows"]} == {
            "top",
            "bottom",
        }
    assert revision_bytes(admin_engine, revision) == before
    assert client.get(base + "/summary", headers=headers[1]).status_code == 200
    assert client.get(base + "/summary", headers=headers[2]).status_code == 404
    assert client.get(base + "/summary").status_code == 401
