"""Actual RLS/PostgreSQL -> frozen MITC4/EB plan -> isolated child -> atomic publication."""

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
from fea_backend.solvers.native.shell.adapter import ENGINE, NativeShellAdapter
from fea_backend.solvers.native.shell.verification import POLICY, benchmark_model
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner.worker import Worker
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_native_plans import revision_bytes
from tests.integration.db.test_preprocessing import pipeline as pipeline
from tests.numerical.shells.test_mitc4_pipeline import ALL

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


def submit(http, pipeline, mode, monkeypatch):
    client, headers, _, _ = http
    value = benchmark_model(mixed=mode in {"mixed", "mechanism"})
    compiler = POLICY.model_dump(mode="json")
    if mode == "pressure":
        value["loads"] = [
            dict(
                id="pressure",
                kind="normal_pressure",
                pattern_id="pattern",
                target_id="shell",
                pressure=2.0,
            )
        ]
    if mode == "selfweight":
        value["loads"] = []
        value["gravity"] = [0, 0, -10]
        value["load_patterns"][0]["self_weight_multiplier"] = 1
    if mode == "settlement":
        compiler["prescribed_displacements"] = [
            dict(node_id=n, dof="UZ", value=0.002) for n in ("n0", "n3")
        ]
    if mode == "mechanism":
        value["elements"][1]["releases_j"] = ["RZ"]
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(value).model_dump(mode="json")
    )
    request = dict(
        analysis=dict(
            kind="linear_static",
            case_ids=["case"],
            output_fields=list(ALL),
            wall_time_seconds=60,
            memory_mib=512,
        ),
        solver=dict(mode="auto", allowed_engines=[ENGINE]),
        settings=dict(compiler=compiler, postprocessing={}),
    )

    def prohibit(*args, **kwargs):
        raise AssertionError("HTTP planning executed MITC4 numerical loops")

    with monkeypatch.context() as guard:
        guard.setattr(NativeShellAdapter, "prepare", prohibit)
        guard.setattr(NativeShellAdapter, "solve", prohibit)
        frozen = client.post(
            prefix + "/analysis-plans",
            headers=headers[0],
            json=dict(revision_id=revision, request=request),
        )
    assert frozen.status_code == 201, frozen.text
    plan = frozen.json()["plan"]
    assert (
        plan["solver"]["engine"] == ENGINE
        and plan["execution"]["result_schema_version"] == "fea-shell-execution/1.0"
    )
    body = dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"])
    auth = {**headers[0], "Idempotency-Key": "mitc4-" + mode}
    job = client.post(prefix + "/analysis-jobs", headers=auth, json=body)
    duplicate = client.post(prefix + "/analysis-jobs", headers=auth, json=body)
    assert job.status_code == 202, job.text
    assert duplicate.json()["job_id"] == job.json()["job_id"]
    return prefix, revision, plan, job


@pytest.mark.parametrize("mode", ["pure", "mixed", "pressure", "selfweight", "settlement"])
def test_mitc4_real_publication_surface_results_and_permissions(
    http, pipeline, admin_engine, monkeypatch, mode
):
    client, headers, worker, _ = http
    prefix, revision, plan, job = submit(http, pipeline, mode, monkeypatch)
    before = revision_bytes(admin_engine, revision)
    result = worker.tick()
    assert isinstance(result, PublishedResult), result
    assert result.quality == "passed" and result.measurements.exit_code == 0
    base = prefix + f"/results/{result.result_id}"
    assert client.get(job.headers["Location"], headers=headers[0]).json()["state"] == "succeeded"
    assert client.get(base + "/summary", headers=headers[0]).status_code == 200
    rows = []
    cursor = None
    for _ in range(12):
        query = client.post(
            base + "/queries",
            headers=headers[0],
            json=dict(field="shell_surface_stress", components=["SXX"], limit=2, cursor=cursor),
        )
        assert query.status_code == 200, query.text
        rows.extend(query.json()["rows"])
        cursor = query.json()["next_cursor"]
        if cursor is None:
            break
    assert cursor is None and len(rows) == 8
    assert {r["surface_side"] for r in rows} == {"top", "bottom"}
    assert all(r["availability"] == [True] and r["unit"] == "Pa" for r in rows)
    if mode == "pure":
        assert next(r for r in rows if r["surface_side"] == "top")["components"][
            0
        ] == pytest.approx(600, rel=2e-10)
    if mode in {"pure", "mixed", "settlement"}:
        response = client.post(
            base + "/queries",
            headers=headers[0],
            json=dict(field="nodal_translation", entity_ids=["n1"], components=["UZ"]),
        )
        EI = 1e7 * 0.1**3 / 12 + (200 if mode == "mixed" else 0)
        expected = -1 / (2 * EI) + (0.002 if mode == "settlement" else 0)
        assert response.json()["rows"][0]["components"][0] == pytest.approx(expected, rel=2e-10)
    else:
        reaction = client.post(
            base + "/queries",
            headers=headers[0],
            json=dict(field="support_force", components=["FZ"]),
        )
        total = sum(r["components"][0] or 0 for r in reaction.json()["rows"])
        assert total == pytest.approx(2 if mode == "pressure" else 100, rel=2e-10, abs=1e-7)
    assert client.get(base + "/summary", headers=headers[2]).status_code == 404
    assert client.get(base + "/summary").status_code == 401
    assert revision_bytes(admin_engine, revision) == before


def test_mitc4_real_drilling_mechanism_never_publishes(http, pipeline, monkeypatch):
    client, headers, worker, _ = http
    _, _, _, job = submit(http, pipeline, "mechanism", monkeypatch)
    assert not isinstance(worker.tick(), PublishedResult)
    status = client.get(job.headers["Location"], headers=headers[0]).json()
    assert status["state"] == "failed" and status["error_code"] == "NUMERICAL_INSTABILITY"
    assert client.get(job.headers["Location"] + "/result", headers=headers[0]).status_code == 404
