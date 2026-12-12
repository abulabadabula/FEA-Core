"""Bounded P-Delta admission, numerical publication and accounting on loopback only."""

import re
import subprocess
import sys
from pathlib import Path
from threading import Event
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.application.result_queries.pdelta import PDeltaService
from fea_backend.domain.advanced3d import PDeltaSettings
from fea_backend.domain.contracts import PlanInput
from fea_backend.domain.execution import ProcessMeasurements
from fea_backend.workers.runner.advanced import validate_advanced_output
from fea_backend.domain.pdelta_task import PDeltaQuery, PDeltaRequest, PDeltaSubmission
from fea_backend.domain.models import CanonicalModel
from fea_backend.errors import BackendError
from fea_backend.infrastructure.backup.common import HEAD as SCHEMA_HEAD
from fea_backend.infrastructure.db.pdelta import PostgresPDeltaPublisher
from fea_backend.infrastructure.artifacts.local import LocalArtifactStore
from fea_backend.workers.runner.pdelta_task import PDeltaRunner
from tests.contracts.test_free_spatial import static_context
from tests.integration.db.test_free_spatial import (
    RUNTIME, cloud, cloud_schema, free_cloud, free_compute_schema, jobs,
    pipeline, registry, reserve, spatial_cloud, spatial_schema,
)
from tests.numerical.native3d.test_advanced3d import column

pytestmark = pytest.mark.postgres


def at_fixture_schema(sql: str) -> str:
    # These historical SQL releases pin the schema that was current when they shipped.
    return sql.replace("'0028_analysis_runs'", f"'{SCHEMA_HEAD}'")


@pytest.fixture(scope="module", autouse=True)
def clean_pdelta_schema(spatial_schema, admin_engine):
    yield
    with admin_engine.begin() as connection:
        connection.exec_driver_sql("""
            DROP POLICY IF EXISTS pdelta_artifact_not_deleted ON fea.artifacts;
            DROP FUNCTION IF EXISTS fea.pdelta_artifact_visible(uuid);
            DROP TABLE IF EXISTS fea.pdelta_result_tombstones;
            DROP FUNCTION IF EXISTS fea.free_cloud_job_valid(fea.analysis_jobs,jsonb);
            DROP FUNCTION IF EXISTS fea.free_cloud_pdelta_enabled();
        """)


def test_pdelta_approval_reservation_and_verified_publication(
    spatial_cloud, spatial_schema, pipeline, admin_engine, app_engine, queue_engine, tmp_path,
):
    script, _ = spatial_schema
    service, queue = spatial_cloud
    for _ in range(2):
        with admin_engine.begin() as connection:
            connection.exec_driver_sql(script("cloud-pdelta.sql"), execution_options={"no_parameters": True})

    identities, scopes = pipeline[2:4]
    identity, scope = identities[0], scopes[0]
    project = scope.project_id
    models = pipeline[0]
    document = column(4, 25000, 1000)
    model = CanonicalModel.model_validate(document)
    source = model.model_dump_json().encode()
    created = models.create(identity, project, "Local P-Delta column", 3)
    draft = models.save_draft(identity, project, created.branch.branch_id, source, "canonical-si/1", None)
    revision = models.publish(identity, project, created.branch.branch_id, draft.draft.draft_id,
        source, "canonical-si/1", None, if_match=created.etag, draft_etag=draft.etag).revision

    context = static_context("native-connected-3d", document)
    plan = service.plans.create(identity, project, revision.revision_id,
        PlanInput(analysis=context.plan.request, settings=context.plan.execution.settings)).plan
    store = LocalArtifactStore(tmp_path / "objects")
    artifacts = ArtifactService(service.authorization, service.work, lambda: store, max_bytes=1048576)
    pdelta = PDeltaService(service, artifacts)
    settings = PDeltaSettings(case_ids=(model.load_cases[0].id,))
    review = pdelta.review(identity, project, plan.plan_id,
        PDeltaRequest(settings=settings, wall_time_seconds=30, memory_mib=512))
    assert not review.issues
    request = PDeltaSubmission(task=review.task, expected_review_hash=review.review_hash)
    key = "pdelta-local-" + uuid4().hex

    with service.work(scope) as uow:
        assert uow.jobs.compute_status()["pdelta"] is False
    with pytest.raises(BackendError) as paused:
        pdelta.submit(identity, project, plan.plan_id, request, key)
    assert paused.value.code == "CLOUD_PLAN_UNSUPPORTED"
    with app_engine.begin() as connection, pytest.raises(DBAPIError) as caught:
        connection.execute(text("SELECT fea.free_cloud_pdelta_enabled()"))
    assert caught.value.orig.sqlstate == "42501"

    with admin_engine.begin() as connection:
        assert connection.scalar(text("SELECT count(*) FROM fea.cloud_admissions")) == 0
        connection.execute(text("UPDATE fea.cloud_control SET approved_pdelta_sha256=:sha"), {"sha": RUNTIME})
    with service.work(scope) as uow:
        assert uow.jobs.compute_status()["pdelta"] is True
    excessive = pdelta.review(identity, project, plan.plan_id, PDeltaRequest(
        settings=settings.model_copy(update={"max_reduced_dofs": 601}),
        wall_time_seconds=30, memory_mib=512))
    with pytest.raises(BackendError) as oversize:
        pdelta.submit(identity, project, plan.plan_id,
            PDeltaSubmission(task=excessive.task, expected_review_hash=excessive.review_hash), key)
    assert oversize.value.code == "CLOUD_PLAN_UNSUPPORTED"

    job = pdelta.submit(identity, project, plan.plan_id, request, key).job
    assert (job.kind, job.state, job.max_attempts) == ("p_delta", "queued", 1)
    assert pdelta.submit(identity, project, plan.plan_id, request, key).job.job_id == job.job_id
    with service.work(scope) as uow:
        assert uow.jobs.compute_status()["remaining"]["account_day"] == 1
        assert uow.jobs.prepare_delivery(job.job_id) == (1, 1)
        uow.commit()
    assert queue.admit_consumer(job.job_id, 1, "snap_local")
    lease = queue.claim_notified(uuid4(), service.check_execution, job.job_id, 1)
    assert lease is not None
    with pytest.raises(DBAPIError) as caught:
        reserve(queue_engine, lease.token.attempt_id, "b" * 64)
    assert caught.value.orig.sqlstate == "FQ204"
    reserve(queue_engine, lease.token.attempt_id)
    with pytest.raises(DBAPIError):
        reserve(queue_engine, lease.token.attempt_id)
    with admin_engine.connect() as connection:
        assert connection.execute(text(
            "SELECT creations,cpu_seconds,memory_gb_seconds,builds,consumers FROM fea.free_cloud_usage"
        )).one() == (1, 75, 240, 0, 1)

    def execute(context, directory, cancelled, attempt):
        assert attempt == lease.token.attempt_id and not cancelled()
        output = directory / "output"
        output.mkdir(parents=True)
        input_file = directory / "context.json"
        input_file.write_text(context.model_dump_json(), encoding="utf-8")
        src = Path(__file__).resolve().parents[3] / "src"
        result = subprocess.run([sys.executable, "-I", "-c",
            "import runpy,sys;sys.path.insert(0,sys.argv.pop(1));"
            "runpy.run_module('fea_backend.workers.advanced_child',run_name='__main__')",
            str(src), str(input_file)], cwd=output, check=True, timeout=20)
        measured = ProcessMeasurements(isolation="vercel-sandbox-linux/1",
            pid=1, exit_code=result.returncode, elapsed_ms=1, cpu_ms=1, peak_memory_bytes=1,
            log_bytes=0, output_bytes=sum(p.stat().st_size for p in output.iterdir()), error_code=None)
        return validate_advanced_output(context, output, measured, cancelled)

    runner = PDeltaRunner(queue, service, artifacts, PostgresPDeltaPublisher(queue),
        tmp_path / "work", Event(), executor=execute, output_bytes=1048576)
    result = runner.run(lease)
    assert result.state == "succeeded"
    queue.release_sandbox(lease)
    rows = pdelta.responses(identity, project, job.job_id, PDeltaQuery(case_id=settings.case_ids[0], limit=10))
    assert len(rows.rows) == 10
    artifact_id = pdelta.status(identity, project, job.job_id).output.artifact.artifact_id
    assert pdelta.receipt(identity, project, job.job_id).quality.status == "passed"
    with service.work(scope) as uow:
        assert uow.jobs.pdelta_result_jobs((job.job_id, uuid4())) == (job.job_id,)
        uow.jobs.tombstone_pdelta_result(job.job_id)
        uow.jobs.tombstone_pdelta_result(job.job_id)
        uow.commit()
    deleted = pdelta.status(identity, project, job.job_id)
    assert deleted.job.state == "succeeded" and deleted.output is None
    with service.work(scope) as uow:
        assert uow.jobs.pdelta_result_jobs((job.job_id,)) == ()
        with pytest.raises(BackendError):
            uow.artifacts.get(artifact_id)
    with pytest.raises(BackendError) as caught:
        pdelta.responses(identity, project, job.job_id, PDeltaQuery(case_id=settings.case_ids[0]))
    assert caught.value.code == "PDELTA_RESULT_NOT_READY"

    queued = pdelta.submit(identity, project, plan.plan_id, request, key + "-stale").job
    with service.work(scope) as uow:
        ids = uow.jobs.model_pdelta_candidates(created.model.model_id)
        assert ids == (queued.job_id,)
        assert uow.jobs.model_pdelta_candidates(uuid4()) == ()
    queue.recover_model_pdelta(identity.principal_id, project, ids)
    assert pdelta.status(identity, project, queued.job_id).job.state == "queued"
    with admin_engine.begin() as connection:
        connection.execute(text("""
            UPDATE fea.analysis_jobs SET available_at=clock_timestamp()-interval '16 minutes'
            WHERE id=:job
        """), {"job": queued.job_id})
    queue.recover_model_pdelta(uuid4(), project, ids)
    assert pdelta.status(identity, project, queued.job_id).job.state == "queued"
    queue.recover_model_pdelta(identity.principal_id, project, ids)
    assert pdelta.status(identity, project, queued.job_id).job.state == "cancelled"


def test_pdelta_release_and_rollback_preserve_approval_and_usage(
    spatial_cloud, spatial_schema, admin_engine,
):
    script, _ = spatial_schema
    previous = "9957d5ee2a14b5b813eeb0725d2ffc3ffe1b1c43736c24508047776406751022"
    current = re.search(r"approved_pdelta_sha256='([0-9a-f]{64})'", script("cloud-pdelta-resume.sql"))[1]
    with admin_engine.begin() as connection:
        connection.exec_driver_sql(script("cloud-pdelta.sql"), execution_options={"no_parameters": True})
        connection.execute(text("""
            UPDATE fea.cloud_control SET approved_runtime_sha256=:previous,approved_pdelta_sha256=NULL,
              snapshot_expires_at=clock_timestamp()+interval '2 days'
            WHERE singleton
        """), {"previous": previous})
        deployed = script("cloud-planar-modal.sql").split(
            "CREATE OR REPLACE FUNCTION fea.free_static_plan_valid", 1
        )[1].replace("fe8361c59239284de938a077c450f44dcad461a21c4ad917e0c512833f206490", previous)
        connection.exec_driver_sql("CREATE OR REPLACE FUNCTION fea.free_static_plan_valid" + deployed)
        connection.exec_driver_sql("""
            INSERT INTO fea.free_cloud_usage(period,creations,cpu_seconds,builds)
            VALUES(date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC')::date,4,750,2)
        """)
    query = text("""
        SELECT accepting,approved_runtime_sha256,approved_pdelta_sha256,
          free_approval_expires_at,snapshot_expires_at,creations,cpu_seconds,builds
        FROM fea.cloud_control CROSS JOIN fea.free_cloud_usage WHERE singleton
    """)
    with admin_engine.connect() as connection:
        baseline = tuple(connection.execute(query).one())
    for operation, expected in (
        ("apply", (False, current, None)),
        ("resume", (True, current, current)),
        ("rollback", (False, previous, None)),
    ):
        with admin_engine.begin() as connection:
            if operation == "rollback":
                connection.execute(text("UPDATE fea.cloud_control SET accepting=false WHERE singleton"))
            connection.exec_driver_sql(
                at_fixture_schema(script(f"cloud-pdelta-{operation}.sql")),
                execution_options={"no_parameters": True},
            )
        with admin_engine.connect() as connection:
            status = tuple(connection.execute(query).one())
            assert status[:3] == expected
            assert status[3:] == baseline[3:]


def test_saved_nonlinear_case_cannot_run_as_linear_or_use_different_controls(spatial_cloud, pipeline):
    import json

    from fea_backend.domain.queries import SubmitJobRequest

    service, _ = spatial_cloud
    models, identity, scope = pipeline[0], pipeline[2][0], pipeline[3][0]
    project = scope.project_id
    examples = Path(__file__).resolve().parents[3] / "examples"
    workspace = json.loads((examples / "clients/cantilever-fea3d.json").read_bytes())
    selected = workspace["model"]["loadCases"][0]
    selected.update(type="Nonlinear Static", geometricNonlinearity="p_delta", pDelta={"load_steps": 7})
    created = models.create(identity, project, "Nonlinear case fixture", 3)
    source = json.dumps(workspace).encode()
    draft = models.save_draft(identity, project, created.branch.branch_id, source, "frontend-fea3d-workspace-v1", None)
    published = models.publish(identity, project, created.branch.branch_id, draft.draft.draft_id,
        source, "frontend-fea3d-workspace-v1", None, if_match=created.etag, draft_etag=draft.etag).revision
    with service.work(scope) as uow:
        snapshot = uow.revisions.get(scope, published.revision_id)
    canonical = json.loads(snapshot.canonical_json)["model"]
    preview = static_context("native-connected-3d", canonical).plan
    request = PlanInput(analysis=preview.request, settings=preview.execution.settings)
    plan = service.plans.create(identity, project, published.revision_id, request).plan
    execution = SubmitJobRequest(plan_id=plan.plan_id, expected_plan_hash=plan.plan_hash)
    with pytest.raises(BackendError) as caught:
        service.submit_plan(identity, project, execution, "nonlinear-linear-refused")
    assert caught.value.code == "NONLINEAR_CASE_REQUIRES_TYPED_JOB"

    artifacts = ArtifactService(service.authorization, service.work, lambda: None)
    pdelta = PDeltaService(service, artifacts)
    case_id = f"case:{selected['id']}"
    settings = PDeltaSettings(case_ids=(case_id,), load_steps=7)
    body = PDeltaRequest(settings=settings, wall_time_seconds=30, memory_mib=512)
    valid = pdelta.review(identity, project, plan.plan_id, body)
    assert valid.task is not None and valid.task.settings.load_steps == 7
    modified = body.model_copy(update={"settings": settings.model_copy(update={"load_steps": 8})})
    refused = pdelta.review(identity, project, plan.plan_id, modified)
    assert refused.task is None and refused.issues[0].code == "PDELTA_CASE_SETTINGS_CHANGED"


@pytest.mark.parametrize("release, previous", [
    ("cloud-latency", "f517fa89ba0a49de0520824bf826e09da07a223f096a907c64639b6e2b0c258a"),
    ("cloud-result-ui", "40caacfad1b74ab70cd466de0400ae59c1297f6b1695df227d38cd0cb26396bb"),
])
def test_runtime_release_requires_pause_and_preserves_usage(
    spatial_cloud, spatial_schema, admin_engine, release, previous
):
    script, _ = spatial_schema
    activate = f"{release}-activate.sql"
    resume = f"{release}-resume.sql"
    match = re.search(r"new_runtime constant text := '([0-9a-f]{64})'", script(activate))
    assert match is not None
    reviewed = match[1]

    def apply(name, connection):
        connection.exec_driver_sql(
            at_fixture_schema(script(name)), execution_options={"no_parameters": True}
        )

    with admin_engine.begin() as connection:
        apply("cloud-pdelta.sql", connection)
        connection.execute(text("""
            UPDATE fea.cloud_control SET accepting=true, approved_runtime_sha256=:sha,
              approved_pdelta_sha256=:sha, snapshot_expires_at=clock_timestamp()+interval '2 days'
            WHERE singleton
        """), {"sha": previous})
        predicate = "CREATE OR REPLACE FUNCTION fea.free_static_plan_valid"
        deployed = script("cloud-planar-modal.sql").split(predicate, 1)[1].replace(
            "fe8361c59239284de938a077c450f44dcad461a21c4ad917e0c512833f206490", previous,
        )
        connection.exec_driver_sql(predicate + deployed)
        connection.exec_driver_sql("""
            INSERT INTO fea.free_cloud_usage(period,creations,cpu_seconds,builds)
            VALUES(date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC')::date,4,750,2)
        """)

    with pytest.raises(DBAPIError, match="requires paused admission"), admin_engine.begin() as connection:
        apply(activate, connection)

    def status():
        with admin_engine.connect() as connection:
            return tuple(connection.execute(text("""
                SELECT accepting,approved_runtime_sha256,approved_pdelta_sha256,
                  free_approval_expires_at,snapshot_expires_at,creations,cpu_seconds,builds
                FROM fea.cloud_control CROSS JOIN fea.free_cloud_usage WHERE singleton
            """)).one())

    baseline = status()
    assert baseline[:3] == (True, previous, previous)
    with admin_engine.begin() as connection:
        connection.exec_driver_sql("UPDATE fea.cloud_control SET accepting=false WHERE singleton")
    with pytest.raises(DBAPIError, match="modal predicate differs"), admin_engine.begin() as connection:
        apply(resume, connection)
    with admin_engine.begin() as connection:
        apply(activate, connection)
    assert status() == (False, reviewed, None, *baseline[3:])
    with admin_engine.begin() as connection:
        apply(resume, connection)
    assert status() == (True, reviewed, reviewed, *baseline[3:])
