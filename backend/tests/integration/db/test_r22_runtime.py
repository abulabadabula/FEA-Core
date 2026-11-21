"""Installed CLI roles, actual SDK physics and forced-worker lease recovery."""

import json
import os
import socket
import subprocess
import time
from pathlib import Path
from uuid import UUID

import httpx
import pytest
from sqlalchemy import select, text

from fea_backend.config import Settings
from fea_backend.domain.contracts import PlanInput
from fea_backend.domain.jobs import LeaseToken
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.infrastructure.db.mappings import AttemptRow, JobRow, ResultSetRow
from fea_backend.infrastructure.db.queue import PostgresWorkerQueue
from fea_backend.sdk import FEAClient
from fea_backend.solvers.registry import production_registry
from tests.evidence import completion_evidence
from tests.integration.db.test_deployment import RUNTIME_PYTHON, cli
from tests.integration.db.test_deployment import installation as installation
from tests.integration.db.test_deployment import (
    test_cli_services_restart_and_actual_p1_without_cloud as run_flow,
)
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_http_jobs import plan_and_submit, save
from tests.integration.db.test_http_jobs import registry as registry

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize("dimension", [2, 3])
def test_installed_native_init_doctor_services_and_restart(installation, cantilever, dimension):
    directory, _ = installation
    run_flow(installation, cantilever, dimension)
    value = json.loads((directory / "acceptance.json").read_text(encoding="utf-8"))
    value["runtime_python"] = str(Path(RUNTIME_PYTHON).resolve())
    settings = Settings(_env_file=directory / ".env")
    token = json.loads((directory / "credential.json").read_text())["token"]
    for path in directory.glob("*.log"):
        content = path.read_text(encoding="utf-8")
        assert token not in content
        assert settings.database_url.get_secret_value() not in content
        assert settings.worker_database_url.get_secret_value() not in content
    value["logs_have_no_credentials"] = True
    (completion_evidence("R22") / f"services-{dimension}d.json").write_text(
        json.dumps(value, indent=2) + "\n", encoding="utf-8"
    )


def test_forced_worker_death_two_scheduler_recovery_and_stale_fence(installation, cantilever):
    directory, operator_url = installation
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    initialized = cli(
        "init",
        "--directory",
        directory,
        "--port",
        port,
        "--solver",
        "native-2d",
        env={**os.environ, "FEA_INIT_DATABASE_URL": operator_url},
    )
    assert initialized.returncode == 0
    env_file = directory / ".env"
    settings = Settings(_env_file=env_file)
    credential = json.loads((directory / "credential.json").read_text())
    origin = f"http://127.0.0.1:{port}"
    processes = []
    reapers = []
    operator = make_engine(operator_url)
    queue_engine = make_engine(settings.worker_database_url.get_secret_value())

    def start(component, suffix):
        marker = directory / (component + suffix + ".stop")
        stream = (directory / (component + suffix + ".log")).open("wb")
        process = subprocess.Popen(
            [
                RUNTIME_PYTHON,
                "-I",
                "-m",
                "fea_backend.cli",
                component,
                "--env-file",
                str(env_file),
                "--stop-file",
                str(marker),
            ],
            stdout=stream,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        processes.append((process, marker, stream))
        return process

    try:
        start("serve", "-initial")
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            try:
                if (
                    httpx.get(
                        origin + "/api/v1/health/live", timeout=3, trust_env=False
                    ).status_code
                    == 200
                ):
                    break
            except httpx.TransportError:
                pass
            time.sleep(0.1)
        else:
            pytest.fail("Installed API did not start")
        with FEAClient(origin, credential["token"]) as sdk:
            project = sdk.create_project(UUID(credential["tenant_id"]), "R22 forced-death recovery")
            model = sdk.create_model(project.project_id, "Independent cantilever", 2)
            revision = sdk.save_revision(
                project.project_id,
                model.branch.branch_id,
                json.dumps(cantilever),
                "canonical-si/1",
                branch_etag=model.etag,
            )
            request = PlanInput.model_validate(
                dict(
                    analysis=dict(
                        kind="linear_static",
                        case_ids=["case:1"],
                        output_fields=["nodal_translation"],
                        wall_time_seconds=30,
                        memory_mib=512,
                    )
                )
            )
            plan = sdk.create_plan(project.project_id, revision.revision.revision_id, request)
            job = sdk.submit(project.project_id, plan, idempotency_key="r22-force-death")
            worker = start("worker", "-killed")
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                current = sdk.job(project.project_id, job.job_id)
                if current.state == "running":
                    break
                assert current.state == "queued", current
                time.sleep(0.02)
            assert current.state == "running"
            with operator.connect() as connection:
                attempt = (
                    connection.execute(
                        select(AttemptRow).where(AttemptRow.id == current.active_attempt_id)
                    )
                    .mappings()
                    .one()
                )
            old = LeaseToken(
                tenant_id=current.tenant_id,
                project_id=current.project_id,
                job_id=current.job_id,
                attempt_id=current.active_attempt_id,
                worker_id=attempt["worker_id"],
                fencing_token=current.fencing_token,
            )
            worker.kill()
            worker.wait(timeout=10)
            assert sdk.job(project.project_id, job.job_id).state == "running"
            # Expire the real lease as an operator fault; retry budgets stay unchanged.
            with operator.begin() as connection:
                connection.execute(
                    text(
                        "UPDATE fea.job_attempts SET lease_expires_at="
                        "clock_timestamp()-interval '1s' WHERE id=:id"
                    ),
                    {"id": old.attempt_id},
                )
            reapers = [
                subprocess.Popen(
                    [
                        RUNTIME_PYTHON,
                        "-I",
                        "-m",
                        "fea_backend.cli",
                        "scheduler",
                        "--env-file",
                        str(env_file),
                        "--once",
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                for _ in range(2)
            ]
            recovered = []
            for process in reapers:
                stdout, stderr = process.communicate(timeout=45)
                assert process.returncode == 0, stderr.decode()
                recovered.append(json.loads(stdout)["recovered"])
            assert sum(recovered) == 1
            queue = PostgresWorkerQueue(queue_engine, settings.queue_policy)
            with pytest.raises(BackendError) as stale:
                queue.heartbeat(old, lambda _: None)
            assert stale.value.code == "JOB_OWNERSHIP_LOST"
            start("scheduler", "-one")
            start("scheduler", "-two")
            start("worker", "-replacement")
            completed = sdk.wait(project.project_id, job.job_id, timeout=60)
            assert completed.state == "succeeded" and completed.attempt_count == 2
            overview = sdk.summary(project.project_id, job_id=job.job_id)
            from fea_backend.domain.queries import ResultQuery

            rows = list(
                sdk.query_results(
                    project.project_id,
                    overview.result_id,
                    ResultQuery(
                        field="nodal_translation", entity_ids=("node:2",), components=("UY",)
                    ),
                )
            )
            expected = -1000 * 3**3 / (3 * 200e9 * 8.33e-6)
            assert rows[0].components[0] == pytest.approx(expected, rel=2e-11)
            with operator.connect() as connection:
                count = connection.execute(
                    select(ResultSetRow.id).where(ResultSetRow.job_id == job.job_id)
                ).all()
                assert len(count) == 1
                assert (
                    connection.scalar(select(JobRow.reserved_ms).where(JobRow.id == job.job_id))
                    == 0
                )
            (completion_evidence("R22") / "forced-recovery.json").write_text(
                json.dumps(
                    dict(
                        status="passed",
                        runtime_python=str(Path(RUNTIME_PYTHON).resolve()),
                        reaper_recoveries=recovered,
                        stale_fence_code=stale.value.code,
                        attempt_count=completed.attempt_count,
                        result_sets=1,
                        expected_tip_m=expected,
                        actual_tip_m=rows[0].components[0],
                        absolute_error_m=abs(rows[0].components[0] - expected),
                        relative_tolerance=2e-11,
                    ),
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
    finally:
        for process, marker, _ in processes:
            if process.poll() is None:
                marker.touch(exist_ok=True)
        for process, _, stream in processes:
            try:
                process.wait(timeout=20)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)
                stream.close()
        operator.dispose()
        queue_engine.dispose()
        for process in reapers:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5)


def test_rollout_does_not_replan_an_unavailable_pinned_engine(http, pipeline, cantilever):
    client, headers, worker, app = http
    prefix, revision = save(http, pipeline, cantilever)
    response, _ = plan_and_submit(http, prefix, revision, "r22-pinned-disabled")
    submitted = response.json()
    original = app.state.jobs.plan(
        app.state.identity_provider.authenticate(headers[0]["Authorization"][7:]),
        pipeline[3][0].project_id,
        UUID(submitted["job_id"]),
    )
    assert original.solver.engine == "native-2d"
    # A replacement runtime genuinely enables only another installed native engine.
    worker.jobs.plans.registry = production_registry(("native-3d",))
    outcome = worker.tick()
    assert outcome.state == "failed" and outcome.error_code == "PINNED_ENGINE_UNAVAILABLE"
    assert outcome.plan_hash == original.plan_hash and outcome.reserved_ms == 0
    assert (
        client.get(
            prefix + f"/analysis-jobs/{outcome.job_id}/result", headers=headers[0]
        ).status_code
        == 404
    )
    (completion_evidence("R22") / "unavailable-pin.json").write_text(
        json.dumps(
            dict(
                status="passed",
                frozen_engine=original.solver.engine,
                frozen_plan_hash=original.plan_hash,
                replacement_allowlist=["native-3d"],
                error_code=outcome.error_code,
                silently_replanned=False,
                partial_result_exposed=False,
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
