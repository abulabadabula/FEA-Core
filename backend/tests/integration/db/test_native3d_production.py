"""Actual PostgreSQL/RLS -> frozen native-3d plan -> isolated child -> private results."""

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
from fea_backend.solvers.native.frame3d.adapter import Native3DAdapter
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner.worker import Worker
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_native_plans import revision_bytes
from tests.integration.db.test_preprocessing import pipeline as pipeline

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.fixture(scope="session")
def registry():
    value = production_registry(("native-3d",))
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
            solver_allowlist=("native-3d",),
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


def submit(http, pipeline, mode, monkeypatch):
    client, headers, _, _ = http
    value = benchmark_model()
    compiler = {}
    if mode == "uniform":
        value["loads"] = [
            dict(
                id="udl:1",
                kind="uniform_frame",
                pattern_id="pattern:1",
                target_id="member:1",
                coordinate_system="global",
                value=[0, -500, 0],
            )
        ]
    if mode == "release":
        value["elements"][0].update(releases_i=["RZ"], releases_j=["RZ"])
        value["supports"] = [
            dict(node_id=n, fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"])
            for n in ("node:i", "node:j")
        ]
        value["loads"] = [
            dict(
                id="udl:1",
                kind="uniform_frame",
                pattern_id="pattern:1",
                target_id="member:1",
                coordinate_system="local",
                value=[0, -500, 0],
            )
        ]
    if mode == "settlement":
        compiler = dict(prescribed_displacements=[dict(node_id="node:i", dof="UY", value=0.002)])
    if mode == "mechanism":
        value["elements"][0]["releases_i"] = ["RZ"]
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(value).model_dump(mode="json")
    )
    request = dict(
        analysis=dict(
            kind="linear_static",
            case_ids=["case:1"],
            output_fields=[
                "nodal_translation",
                "nodal_rotation",
                "support_force",
                "support_moment",
                "member_force",
                "member_displacement",
            ],
            wall_time_seconds=60,
            memory_mib=512,
        ),
        solver=dict(mode="auto", allowed_engines=["native-3d"]),
        settings=dict(compiler=compiler, postprocessing={}),
    )

    def prohibit(*args, **kwargs):
        raise AssertionError("HTTP planning executed native-3d numerics")

    with monkeypatch.context() as guard:
        guard.setattr(Native3DAdapter, "prepare", prohibit)
        guard.setattr(Native3DAdapter, "solve", prohibit)
        created = client.post(
            prefix + "/analysis-plans",
            headers=headers[0],
            json=dict(revision_id=revision, request=request),
        )
    assert created.status_code == 201, created.text
    plan = created.json()["plan"]
    assert plan["solver"]["engine"] == "native-3d"
    assert plan["execution"]["result_schema_version"] == "fea-native3d-raw/1.0"
    body = dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"])
    auth = {**headers[0], "Idempotency-Key": "native3d-" + mode}
    response = client.post(prefix + "/analysis-jobs", headers=auth, json=body)
    assert response.status_code == 202, response.text
    duplicate = client.post(prefix + "/analysis-jobs", headers=auth, json=body)
    assert duplicate.json()["job_id"] == response.json()["job_id"]
    return prefix, revision, plan, response


@pytest.mark.parametrize(
    "mode,expected",
    [
        ("point", -0.005625),
        ("uniform", -500 * 3**4 / (8 * 200e9 * 8e-6)),
        ("settlement", -0.003625),
        ("release", 0.0),
    ],
)
def test_native3d_real_publication_and_result_access(
    http, pipeline, admin_engine, monkeypatch, mode, expected
):
    client, headers, worker, _ = http
    prefix, revision, plan, submitted = submit(http, pipeline, mode, monkeypatch)
    before = revision_bytes(admin_engine, revision)
    result = worker.tick()
    assert isinstance(result, PublishedResult), result
    assert result.quality == "passed" and result.measurements.exit_code == 0
    assert str(result.plan_id) == plan["plan_id"] and str(result.revision_id) == revision
    path = submitted.headers["Location"]
    assert client.get(path, headers=headers[0]).json()["state"] == "succeeded"
    base = prefix + f"/results/{result.result_id}"
    summary = client.get(base + "/summary", headers=headers[0])
    assert summary.status_code == 200, summary.text
    query = client.post(
        base + "/queries",
        headers=headers[0],
        json=dict(field="nodal_translation", entity_ids=["node:j"], components=["UY"]),
    )
    assert query.status_code == 200, query.text
    assert query.json()["rows"][0]["components"][0] == pytest.approx(expected, rel=2e-11, abs=1e-13)
    assert query.json()["rows"][0]["availability"] == [True]
    assert client.get(base + "/summary", headers=headers[2]).status_code == 404
    assert client.get(base + "/summary").status_code == 401
    assert revision_bytes(admin_engine, revision) == before


def test_native3d_real_mechanism_has_no_published_result(http, pipeline, monkeypatch):
    client, headers, worker, _ = http
    _, _, _, submitted = submit(http, pipeline, "mechanism", monkeypatch)
    result = worker.tick()
    assert not isinstance(result, PublishedResult)
    path = submitted.headers["Location"]
    status = client.get(path, headers=headers[0]).json()
    assert status["state"] == "failed", status
    assert client.get(path + "/result", headers=headers[0]).status_code == 404
