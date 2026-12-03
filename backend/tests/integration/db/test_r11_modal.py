"""Actual PG/HTTP -> frozen modal plan -> isolated native child -> typed queries."""

import json
import math
import os
import subprocess
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select, update

from fea_backend.api.app import create_app
from fea_backend.config import Settings
from fea_backend.domain.execution import PublishedModalResult
from fea_backend.domain.modal import ModalShapeQuery
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.security import ACTIONS
from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.db.mappings import (
    ArtifactRow,
    CredentialRow,
    JobRow,
    MembershipRow,
    ResultSetRow,
)
from fea_backend.infrastructure.db.results import PostgresResultPublisher
from fea_backend.infrastructure.identity.tokens import issue_token, token_digest
from fea_backend.sdk import FEAClient
from fea_backend.solvers.native.connected3d.building_benchmarks import benchmark
from fea_backend.solvers.native.connected3d.verification import floor_benchmark
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner.worker import Worker
from tests.contracts.test_modal_pipeline import modal_request
from tests.evidence import completion_evidence
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_http_streams import network as network
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_preprocessing import pipeline as pipeline

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.fixture(scope="session")
def registry():
    value = production_registry(("native-modal-3d",))
    assert len(value.available()) == 1, value.excluded
    return value


@pytest.fixture(scope="session")
def modal_store(tmp_path_factory):
    return tmp_path_factory.mktemp("modal-store")


@pytest.fixture
def http(jobs, pipeline, app_url, admin_engine, tmp_path, modal_store):
    headers = []
    for scope in pipeline[3]:
        token = issue_token()
        with admin_engine.begin() as conn:
            conn.execute(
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
            solver_allowlist=("native-modal-3d",),
            queue_policy=jobs[0].policy,
            data_dir=modal_store,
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


def submit(http, pipeline, kind="tip"):
    client, headers, _, _ = http
    document = benchmark_model()
    request = modal_request().model_dump(mode="json")
    if kind == "floor":
        document = floor_benchmark()
        request["settings"]["modal"]["mass"] = dict(
            nodal=[dict(node_id=f"t{i}", mass_kg=100 * (i + 1)) for i in range(3)]
        )
        request["settings"]["modal"]["settings"]["modes"] = 6
    elif kind in {"beam-shell", "rigid-ends"}:
        document = benchmark("frame-wall") if kind == "beam-shell" else document
        if kind == "rigid-ends":
            document["elements"][0]["end_geometry"] = dict(
                rigid_length_i=0.4, rigid_length_j=0.3, offset_i=[0, 0.2, 0], offset_j=[0, 0.2, 0]
            )
        request["settings"]["modal"]["mass"] = dict(element_self_mass=True)
        request["settings"]["modal"]["settings"]["modes"] = 12 if kind == "beam-shell" else 5
    elif kind == "load-mass":
        document["loads"][0]["force"] = [0, -9810, 0]
        request["settings"]["modal"]["mass"] = dict(
            load_patterns=[dict(pattern_id="pattern:1", factor=1)],
            projection=[0, -1, 0],
            gravity_m_s2=9.81,
        )
    elif kind == "mechanism":
        document["elements"][0]["releases_i"] = ["RZ"]
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(document).model_dump(mode="json")
    )
    created = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=request),
    )
    assert created.status_code == 201, created.text
    plan = created.json()["plan"]
    assert plan["execution"]["modal"]["analysis"]["case_id"] == "modal:1"
    assert plan["execution"]["result_stage"] == "modal"
    assert "postprocessing" not in plan["execution"]["settings"]
    assert plan["execution"]["modal"]["source_revision_hash"] == plan["revision_hash"]
    body = dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"])
    auth = {**headers[0], "Idempotency-Key": "r11-modal-" + kind}
    response = client.post(prefix + "/analysis-jobs", headers=auth, json=body)
    assert response.status_code == 202, response.text
    assert (
        client.post(prefix + "/analysis-jobs", headers=auth, json=body).json()["job_id"]
        == response.json()["job_id"]
    )
    return prefix, revision, plan, response.json()


def assert_absent(admin_engine, job_id):
    with admin_engine.connect() as conn:
        assert (
            conn.scalar(select(ResultSetRow.id).where(ResultSetRow.job_id == UUID(job_id))) is None
        )
        assert not list(
            conn.scalars(
                select(ArtifactRow.id).where(
                    ArtifactRow.job_id == UUID(job_id), ArtifactRow.state == "published"
                )
            )
        )
        assert conn.scalar(select(JobRow.state).where(JobRow.id == UUID(job_id))) != "succeeded"


@pytest.mark.parametrize("kind", ["tip", "floor", "beam-shell", "rigid-ends", "load-mass"])
def test_real_modal_worker_publishes_and_queries(http, pipeline, admin_engine, kind):
    client, headers, worker, app = http
    prefix, revision, plan, job = submit(http, pipeline, kind)
    value = worker.tick()
    assert isinstance(value, PublishedModalResult), value
    assert str(value.revision_id) == revision and value.plan_id == UUID(plan["plan_id"])
    assert value.measurements.isolation == "windows-job-object/1" and value.measurements.pid > 0
    assert value.quality == "passed" and value.header.normalization.quality.status == "passed"
    response = client.get(
        prefix + f"/analysis-jobs/{job['job_id']}/modal-result", headers=headers[0]
    )
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.json()["analysis"] == "modal"
    assert response.json()["provenance"]["summary"]["shape_is_physical_displacement"] is False
    presentations = client.get(
        prefix + "/analysis-result-presentations", headers=headers[0],
        params={"revision_id": revision, "job_id": job["job_id"]},
    )
    assert presentations.status_code == 200, presentations.text
    [presentation] = presentations.json()
    assert presentation["overview"] == response.json()
    assert presentation["manifest"]["result_id"] == str(value.result_id)
    for mode in value.header.normalization.summary.modes:
        offset, rows = 0, []
        while True:
            page = client.post(
                prefix + f"/results/{value.result_id}/modal-shapes",
                headers=headers[0],
                json=dict(mode_id=mode.mode_id, offset=offset, limit=2 if kind == "tip" else 200),
            )
            assert page.status_code == 200, page.text
            assert page.json()["shape_is_physical_displacement"] is False
            rows.extend(page.json()["rows"])
            offset = page.json()["next_offset"]
            if offset is None:
                break
        assert len(rows) == len(value.header.dofs)
        assert max(abs(r["amplitude"]) for r in rows if r["dof"].startswith("U")) == pytest.approx(
            1
        )
        assert all(r["unit"] == ("1" if r["dof"].startswith("U") else "1/m") for r in rows)
    assert (
        client.get(prefix + f"/results/{value.result_id}/manifest", headers=headers[0]).status_code
        == 200
    )
    assert (
        client.get(prefix + f"/results/{value.result_id}/summary", headers=headers[0]).status_code
        == 422
    )
    static_query = dict(case_id="case:1", field="nodal_translation")
    assert (
        client.post(
            prefix + f"/results/{value.result_id}/queries", headers=headers[0], json=static_query
        ).status_code
        == 422
    )
    assert (
        client.get(
            prefix + f"/results/{value.result_id}/modal-summary", headers=headers[2]
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/projects/{pipeline[3][1].project_id}/results/{value.result_id}/modal-summary",
            headers=headers[0],
        ).status_code
        == 404
    )
    if kind in {"tip", "load-mass"}:
        expected = [
            math.sqrt(k / 1000) / (2 * math.pi)
            for k in (3 * 200e9 * 4e-6 / 27, 3 * 200e9 * 8e-6 / 27, 200e9 * 0.01 / 3)
        ]
        assert [m.frequency_hz for m in value.header.normalization.summary.modes] == pytest.approx(
            expected, rel=1e-10
        )
    with admin_engine.connect() as conn:
        assert (
            len(
                list(
                    conn.scalars(
                        select(ArtifactRow.id).where(
                            ArtifactRow.job_id == value.job_id, ArtifactRow.state == "published"
                        )
                    )
                )
            )
            == 3
        )
        assert conn.scalar(select(JobRow.reserved_ms).where(JobRow.id == value.job_id)) == 0
        references = inventory(conn, worker.artifacts.store.store_id, code="BACKUP_INVALID")
        assert references.results >= 1
    descriptor_url = prefix + f"/analysis-jobs/{job['job_id']}/result-descriptor"
    descriptor = client.get(descriptor_url, headers=headers[0])
    assert descriptor.status_code == 200
    assert descriptor.headers["Cache-Control"] == "private, no-store"
    assert descriptor.json() == dict(
        result_id=str(value.result_id),
        job_id=job["job_id"],
        revision_id=revision,
        plan_id=plan["plan_id"],
        attempt_id=str(value.attempt_id),
        analysis="modal",
    )
    assert client.get(descriptor_url, headers=headers[2]).status_code == 404
    with admin_engine.begin() as conn:
        conn.execute(
            update(CredentialRow)
            .where(
                CredentialRow.token_hash
                == token_digest(headers[0]["Authorization"].removeprefix("Bearer "))
            )
            .values(scopes=["model:read", "results:read"])
        )
    assert (
        client.get(prefix + f"/analysis-plans/{plan['plan_id']}", headers=headers[0]).status_code
        == 403
    )
    assert client.get(descriptor_url, headers=headers[0]).status_code == 200
    # Reauthorization also applies to warmed summary/shape reads.
    with admin_engine.begin() as conn:
        conn.execute(
            update(CredentialRow)
            .where(
                CredentialRow.token_hash
                == token_digest(headers[0]["Authorization"].removeprefix("Bearer "))
            )
            .values(revoked_at=datetime.now(UTC))
        )
    assert client.get(descriptor_url, headers=headers[0]).status_code == 401
    assert (
        client.get(
            prefix + f"/results/{value.result_id}/modal-summary", headers=headers[0]
        ).status_code
        == 401
    )


def test_modal_sdk_over_actual_tcp(http, pipeline, network):
    prefix, _, _, job = submit(http, pipeline)
    value = http[2].tick()
    assert isinstance(value, PublishedModalResult), value
    with FEAClient(
        str(network[0].base_url).rstrip("/"), http[1][0]["Authorization"].removeprefix("Bearer ")
    ) as sdk:
        overview = sdk.modal_result(pipeline[3][0].project_id, UUID(job["job_id"]))
        assert overview.result_id == value.result_id
        descriptor = sdk.result_descriptor(pipeline[3][0].project_id, UUID(job["job_id"]))
        assert descriptor.result_id == value.result_id and descriptor.analysis == "modal"
        assert sdk.modal_summary(pipeline[3][0].project_id, value.result_id) == overview
        page = sdk.modal_shapes(
            pipeline[3][0].project_id, value.result_id, ModalShapeQuery(mode_id="mode:1", limit=2)
        )
        assert len(page.rows) == 2 and page.next_offset == 2


def test_noneditable_installed_modal_worker(http, pipeline, app_url, queue_engine, tmp_path):
    _, _, _, job = submit(http, pipeline)
    environment = {k: v for k, v in os.environ.items() if not k.startswith("FEA_")}
    environment.update(
        FEA_PROFILE="local",
        FEA_DATABASE_URL=app_url,
        FEA_WORKER_DATABASE_URL=queue_engine.url.render_as_string(hide_password=False),
        FEA_DATA_DIR=str(http[3].state.settings.data_dir),
        FEA_SOLVER_ALLOWLIST='["native-modal-3d"]',
        FEA_QUEUE_POLICY=http[3].state.settings.queue_policy.model_dump_json(),
    )
    command = [os.environ["FEA_TEST_RUNTIME_PYTHON"], "-I", "-m", "fea_backend.workers", "--once"]
    run = subprocess.run(
        command, cwd=tmp_path, env=environment, capture_output=True, text=True, timeout=60
    )
    assert run.returncode == 0, run.stdout + run.stderr
    value = http[3].state.results.for_job_any(
        pipeline[2][0], pipeline[3][0].project_id, UUID(job["job_id"])
    )
    assert isinstance(value, PublishedModalResult), value
    receipt = completion_evidence("R11") / f"installed-worker-{value.job_id}.json"
    receipt.write_text(
        json.dumps(dict(command=command, result=value.model_dump(mode="json")), indent=2) + "\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize("fault", ["cancel", "revoke", "tamper", "output_limit", "mechanism"])
def test_modal_failure_never_publishes(http, pipeline, admin_engine, monkeypatch, fault):
    import fea_backend.workers.runner.numerical as numerical
    import fea_backend.workers.runner.worker as runner

    _, _, worker, app = http
    triggered = []
    prefix, _, _, job = submit(http, pipeline, "mechanism" if fault == "mechanism" else "tip")
    if fault == "cancel":
        execute = runner.execute

        def cancelled(context, directory, cancel, progress):
            def observe(event):
                progress(event)
                if event.phase == "validating":
                    triggered.append("cancel")
                    app.state.jobs.cancel(
                        pipeline[2][0], pipeline[3][0].project_id, UUID(job["job_id"])
                    )

            return execute(context, directory, cancel, observe)

        monkeypatch.setattr(runner, "execute", cancelled)
    elif fault == "revoke":
        publish = worker.publisher.publish

        def revoked(*args):
            triggered.append("revoke")
            with admin_engine.begin() as conn:
                conn.execute(
                    update(MembershipRow)
                    .where(
                        MembershipRow.tenant_id == pipeline[3][0].tenant_id,
                        MembershipRow.user_id == pipeline[3][0].principal_id,
                    )
                    .values(active=False)
                )
            return publish(*args)

        monkeypatch.setattr(worker.publisher, "publish", revoked)
    elif fault == "tamper":
        validate = numerical.validate_output

        def tampered(context, directory):
            triggered.append("tamper")
            raw = json.loads((directory / "raw.json").read_bytes())
            raw["modal_data"]["result"]["modes"][0]["frequency_hz"] *= 2
            (directory / "raw.json").write_text(json.dumps(raw), encoding="utf-8")
            return validate(context, directory)

        monkeypatch.setattr(numerical, "validate_output", tampered)
    elif fault == "output_limit":
        worker.output_bytes = 1024
    value = worker.tick()
    assert not isinstance(value, PublishedModalResult)
    assert_absent(admin_engine, job["job_id"])
    if fault in {"cancel", "revoke", "tamper"}:
        assert fault in triggered
    if fault in {"output_limit", "mechanism"}:
        with admin_engine.connect() as conn:
            code = conn.scalar(select(JobRow.error_code).where(JobRow.id == UUID(job["job_id"])))
        assert code == ("OUTPUT_LIMIT" if fault == "output_limit" else "ADVANCED_INSTABILITY")
    if fault == "cancel":
        response = http[0].get(prefix + f"/analysis-jobs/{job['job_id']}", headers=http[1][0])
        assert response.json()["state"] == "cancelled", response.text
