"""One real modal publication plus durable spectrum reservation/retention/cancellation."""

import io
import json
from uuid import uuid4

import pytest
from sqlalchemy import func, select, update

from fea_backend.application.result_queries.modal import ModalQueries
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import AnalysisPlan
from fea_backend.domain.execution import ProcessLimits, PublishedModalResult
from fea_backend.domain.jobs import JobOptions
from fea_backend.domain.modal import ModalReferenceQuery
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import contract_hash, digest
from fea_backend.domain.spectrum_dependency import SpectrumDependencyQuery
from fea_backend.domain.spectrum_output import SpectrumTaskOutput
from fea_backend.domain.spectrum_task import FrozenSpectrumTask
from fea_backend.errors import BackendError
from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.db.mappings import JobRow
from fea_backend.infrastructure.db.spectrum import PostgresSpectrumPublisher
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from fea_backend.workers.monitor.lease import LeaseMonitor
from fea_backend.workers.runner.spectrum import execute_saved_spectrum
from tests.integration.db.test_r11_modal import http as http
from tests.integration.db.test_r11_modal import jobs as jobs
from tests.integration.db.test_r11_modal import modal_store as modal_store
from tests.integration.db.test_r11_modal import pipeline as pipeline
from tests.integration.db.test_r11_modal import registry as registry
from tests.integration.db.test_r11_modal import submit
from tests.numerical.native3d.test_spectrum_quality import spectrum

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize("finish", ["cancel", "publish", "dispatch"])
def test_durable_spectrum_parent_reserve_claim_cancel(
    http, pipeline, jobs, admin_engine, tmp_path, finish
):
    _, _, worker, app = http
    _, _, payload, _ = submit(http, pipeline)
    parent = worker.tick()
    assert isinstance(parent, PublishedModalResult)
    plan = AnalysisPlan.model_validate(payload)
    frozen = plan.execution.modal
    query = SpectrumDependencyQuery(
        settings=spectrum(),
        modal=ModalReferenceQuery(
            revision_id=parent.revision_id,
            input=frozen.analysis,
            input_hash=contract_hash(frozen),
            mass_hash=frozen.mass_hash,
            dependency_hash=frozen.modal_dependency_hash,
            compiled_hash=frozen.compiled_hash,
            mesh_hash=None,
            implementation_hash=frozen.runtime_source_hash,
        ),
    )
    task = FrozenSpectrumTask(
        source_result_id=parent.result_id,
        source_manifest_checksum=parent.manifest_artifact.checksum,
        source_raw_checksum=parent.raw_artifact.checksum,
        query=query,
        wall_time_seconds=30,
        memory_mib=512,
    )
    identity, project = pipeline[2][0], pipeline[3][0].project_id
    scope = app.state.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
    key = digest(b"r14-durable-spectrum-task")
    request = contract_hash(task)
    with app.state.jobs.work(scope) as uow:
        job = uow.jobs.submit(
            plan, identity, key, request, JobOptions(max_attempts=1), jobs[0].policy, spectrum=task
        )
        uow.commit()
    assert job.kind == "response_spectrum" and job.reserved_ms == 30000
    with app.state.jobs.work(scope) as uow:
        same = uow.jobs.submit(
            plan, identity, key, request, JobOptions(max_attempts=1), jobs[0].policy, spectrum=task
        )
        assert same.job_id == job.job_id
        uow.commit()
    with admin_engine.connect() as conn:
        row = conn.execute(
            select(JobRow.source_result_id, JobRow.task_payload).where(JobRow.id == job.job_id)
        ).one()
        assert row.source_result_id == parent.result_id and row.task_payload == task.model_dump(
            mode="json"
        )
        assert inventory(conn, app.state.artifacts.store.store_id, code="BACKUP_INVALID").jobs >= 2
    with pytest.raises(BackendError):
        app.state.results.delete(identity, project, parent.result_id)
    if finish == "dispatch":
        from threading import Event

        from fea_backend.workers.runner.spectrum_task import SpectrumRunner

        worker.spectrum_runner = SpectrumRunner(
            jobs[1],
            app.state.jobs,
            app.state.artifacts,
            ModalQueries(app.state.results, app.state.artifacts),
            PostgresSpectrumPublisher(jobs[1]),
            tmp_path / "worker",
            Event(),
        )
        assert worker.tick().state == "succeeded"
        assert app.state.jobs.get(identity, project, job.job_id).reserved_ms == 0
        return
    lease = jobs[1].claim(uuid4(), app.state.jobs.check_execution)
    assert lease.job.job_id == job.job_id and lease.task_payload == task.model_dump(mode="json")
    with pytest.raises(BackendError):
        with jobs[1].transaction() as session:
            session.execute(
                update(JobRow)
                .where(JobRow.id == job.job_id)
                .values(
                    state="succeeded",
                    finished_at=func.clock_timestamp(),
                    active_attempt_id=None,
                    reserved_ms=0,
                )
            )
    if finish == "publish":
        model = compile_model(
            CanonicalModel.model_validate(benchmark_model()),
            CompileRequest(
                revision_id=plan.revision_id,
                revision_hash=plan.revision_hash,
                settings=plan.execution.settings.compiler,
            ),
        ).model
        assert model is not None
        publisher = PostgresSpectrumPublisher(jobs[1])
        with LeaseMonitor(jobs[1], lease, app.state.jobs.check_execution, 0.1):
            verified, measurements = execute_saved_spectrum(
                ModalQueries(app.state.results, app.state.artifacts),
                identity,
                project,
                parent.result_id,
                query,
                model,
                ProcessLimits(wall_seconds=30, cpu_seconds=30, memory_mib=512),
                tmp_path / "solve",
            )
            data = json.dumps(
                verified.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
            ).encode()
            staged = app.state.artifacts.stage(
                identity,
                project,
                io.BytesIO(data),
                format="json",
                media_type="application/json",
                kind="result_manifest",
                revision_id=plan.revision_id,
                job_id=job.job_id,
                attempt_id=lease.token.attempt_id,
            )
            staged = app.state.artifacts.verify_staged(identity, project, staged.artifact_id)
            output = SpectrumTaskOutput(
                artifact=staged.reference(),
                input_hash=verified.raw.input_hash,
                modal_raw_hash=verified.raw.modal_raw_hash,
                measurements=measurements,
            )
            with pytest.raises(BackendError):
                with jobs[1].transaction() as session:
                    session.execute(
                        update(JobRow)
                        .where(JobRow.id == job.job_id)
                        .values(task_output=output.model_dump(mode="json"))
                    )
            completed = publisher.publish(
                lease.token, app.state.jobs.check_execution, staged, output, verified
            )
        assert completed.state == "succeeded" and completed.reserved_ms == 0
        with pytest.raises(BackendError):
            publisher.publish(
                lease.token.model_copy(update={"worker_id": uuid4()}),
                app.state.jobs.check_execution,
                staged,
                output,
                verified,
            )
        assert (
            publisher.publish(
                lease.token, app.state.jobs.check_execution, staged, output, verified
            ).job_id
            == job.job_id
        )
        with admin_engine.connect() as conn:
            assert (
                inventory(conn, app.state.artifacts.store.store_id, code="BACKUP_INVALID").jobs >= 2
            )
        return
    cancelled = app.state.jobs.cancel(identity, project, job.job_id)
    assert cancelled.state == "cancel_requested"
    assert jobs[1].acknowledge_cancel(lease.token).state == "cancelled"
    assert app.state.jobs.get(identity, project, job.job_id).reserved_ms == 0
    app.state.results.delete(identity, project, parent.result_id)
