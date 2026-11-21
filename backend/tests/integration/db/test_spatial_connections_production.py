"""Real PostgreSQL -> HTTP frozen plan -> isolated spatial MPC child -> result query."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert

from fea_backend.api.app import create_app
from fea_backend.config import Settings
from fea_backend.domain.execution import PublishedResult
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.security import ACTIONS
from fea_backend.infrastructure.db.mappings import CredentialRow
from fea_backend.infrastructure.db.results import PostgresResultPublisher
from fea_backend.infrastructure.identity.tokens import issue_token, token_digest
from fea_backend.solvers.native.connected3d.adapter import ENGINE, NativeConnected3DAdapter
from fea_backend.solvers.native.connected3d.verification import (
    OUTPUTS,
    POLICY,
    floor_benchmark,
    rigid_benchmark,
    wall_benchmark,
)
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner.worker import Worker
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_native_plans import revision_bytes
from tests.integration.db.test_preprocessing import pipeline as pipeline

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.fixture(scope="session")
def registry():
    value = production_registry((ENGINE,))
    assert len(value.available()) == 1, value.excluded
    return value


@pytest.fixture
def http(jobs, pipeline, app_url, admin_engine, tmp_path):
    headers = []
    for scope in pipeline[3]:
        token = issue_token()
        with admin_engine.begin() as connection:
            connection.execute(
                insert(CredentialRow).values(
                    id=uuid4(),
                    user_id=scope.principal_id,
                    tenant_id=scope.tenant_id,
                    kind="local",
                    token_hash=token_digest(token),
                    scopes=sorted(ACTIONS),
                    expires_at=datetime.now(UTC) + timedelta(hours=1),
                )
            )
        headers.append({"Authorization": "Bearer " + token})
    app = create_app(
        Settings(
            database_url=app_url,
            solver_allowlist=(ENGINE,),
            queue_policy=jobs[0].policy,
            data_dir=tmp_path / "store",
        )
    )
    worker = Worker(
        jobs[1],
        app.state.jobs,
        app.state.artifacts,
        PostgresResultPublisher(jobs[1]),
        tmp_path / "work",
        heartbeat_seconds=0.1,
    )
    with TestClient(app, base_url="http://127.0.0.1") as client:
        yield client, headers, worker, app


@pytest.mark.parametrize("mode", ("floor", "wall", "rigid", "uniform", "eccentric", "selfweight"))
def test_connected_real_publication(http, pipeline, admin_engine, monkeypatch, mode):
    client, headers, worker, _ = http
    doc = (
        floor_benchmark()
        if mode == "floor"
        else wall_benchmark()
        if mode == "wall"
        else rigid_benchmark(distributed=mode == "uniform")
    )
    if mode == "eccentric":
        doc["elements"][0]["end_geometry"].update(offset_i=[0, 0, 0.2], offset_j=[0, 0, 0.2])
    if mode == "selfweight":
        doc["loads"] = []
        doc["gravity"] = [0, -10, 0]
        doc["load_patterns"][0]["self_weight_multiplier"] = 1
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(doc).model_dump(mode="json")
    )
    before = revision_bytes(admin_engine, revision)
    fields = OUTPUTS + (
        (
            "shell_membrane_force",
            "shell_bending_moment",
            "shell_shear_force",
            "shell_surface_stress",
        )
        if mode == "wall"
        else ()
    )
    request = dict(
        analysis=dict(
            kind="linear_static",
            case_ids=["case:1"],
            output_fields=fields,
            wall_time_seconds=60,
            memory_mib=512,
        ),
        solver=dict(mode="auto", allowed_engines=[ENGINE]),
        settings=dict(compiler=POLICY.model_dump(mode="json"), postprocessing={}),
    )

    def prohibit(*args, **kwargs):
        raise AssertionError("Planning must not solve the spatial model")

    with monkeypatch.context() as guard:
        guard.setattr(NativeConnected3DAdapter, "prepare", prohibit)
        guard.setattr(NativeConnected3DAdapter, "solve", prohibit)
        response = client.post(
            prefix + "/analysis-plans",
            headers=headers[0],
            json=dict(revision_id=revision, request=request),
        )
    assert response.status_code == 201, response.text
    plan = response.json()["plan"]
    body = dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"])
    auth = {**headers[0], "Idempotency-Key": "connected-" + mode}
    job = client.post(prefix + "/analysis-jobs", headers=auth, json=body)
    assert job.status_code == 202, job.text
    assert (
        client.post(prefix + "/analysis-jobs", headers=auth, json=body).json()["job_id"]
        == job.json()["job_id"]
    )
    result = worker.tick()
    assert isinstance(result, PublishedResult), result
    assert result.quality == "passed" and result.measurements.exit_code == 0
    base = prefix + f"/results/{result.result_id}"
    assert client.get(base + "/summary", headers=headers[0]).status_code == 200
    for field in ("constraint_force", "support_force", "member_force"):
        query = client.post(
            base + "/queries", headers=headers[0], json=dict(field=field, limit=100)
        )
        assert query.status_code == 200, query.text
        assert query.json()["rows"]
        if field == "member_force" and mode not in {"floor"}:
            assert all(r["station_reference"] == "elastic_face" for r in query.json()["rows"])
    assert revision_bytes(admin_engine, revision) == before
    assert client.get(base + "/summary", headers=headers[1]).status_code == 200
    assert client.get(base + "/summary", headers=headers[2]).status_code == 404
    assert client.get(base + "/summary").status_code == 401
