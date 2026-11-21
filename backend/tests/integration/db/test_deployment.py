"""Actual local init + CLI API/worker/schedulers + PostgreSQL, no runtime service mocks."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
import pytest
from psycopg import sql
from sqlalchemy.engine import make_url

from fea_backend.config import Settings
from fea_backend.domain.contracts import PlanInput
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.queries import ResultQuery
from fea_backend.runtime.bootstrap import initialize
from fea_backend.sdk import FEAClient
from fea_backend.solvers.native.frame3d.verification import benchmark_model

pytestmark = pytest.mark.postgres
ROOT = Path(__file__).resolve().parents[3]
RUNTIME_PYTHON = os.environ.get("FEA_TEST_RUNTIME_PYTHON", sys.executable)


@pytest.fixture
def installation(admin_url, tmp_path):
    database = "fea_test_install_" + uuid4().hex
    base = make_url(admin_url).set(database="postgres")
    with psycopg.connect(base.render_as_string(hide_password=False), autocommit=True) as conn:
        group_existed = conn.execute(
            "SELECT 1 FROM pg_roles WHERE rolname='fea_queue_worker'"
        ).fetchone()
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
    url = make_url(admin_url).set(database=database).render_as_string(hide_password=False)
    directory = tmp_path / "local-install"
    try:
        yield directory, url
    finally:
        with psycopg.connect(base.render_as_string(hide_password=False), autocommit=True) as conn:
            assert database.startswith("fea_test_install_")
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database)))
            descriptor = directory / "installation.json"
            if descriptor.exists():
                info = json.loads(descriptor.read_text())
                for key in ("api_role", "worker_role"):
                    name = info[key]
                    assert name.startswith(("fea_api_", "fea_worker_"))
                    conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(name)))
            if not group_existed:
                conn.execute("DROP ROLE IF EXISTS fea_queue_worker")


def cli(*args, env=None, timeout=45):
    return subprocess.run(
        [RUNTIME_PYTHON, "-I", "-m", "fea_backend.cli", *map(str, args)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def test_explicit_initialization_refuses_existing_data_and_preserves_private_files(installation):
    directory, url = installation
    result = initialize(directory, url, ("native-2d",))
    assert result["status"] == "initialized"
    original = (directory / ".env").read_bytes()
    with pytest.raises(Exception) as failure:
        initialize(directory, url, ("native-2d",))
    assert failure.value.code == "INIT_DIRECTORY_EXISTS"
    with pytest.raises(Exception) as failure:
        initialize(directory.parent / "other", url, ("native-2d",))
    assert failure.value.code == "INIT_DATABASE_NOT_EMPTY"
    assert not (directory.parent / "other").exists()
    assert (directory / ".env").read_bytes() == original
    settings = Settings(_env_file=directory / ".env")
    assert settings.database_url != settings.worker_database_url
    credential = json.loads((directory / "credential.json").read_text())
    assert credential["token"] not in str(result) and credential["token"] not in repr(settings)
    with psycopg.connect(settings.database_url.get_secret_value()) as conn:
        assert (
            conn.execute(
                "SELECT rolsuper,rolbypassrls,rolcreatedb,rolcreaterole "
                "FROM pg_roles WHERE rolname=current_user"
            ).fetchone()
            == (False,) * 4
        )
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("SELECT * FROM fea.auth_credentials")
        conn.rollback()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM fea.runtime_services")


@pytest.mark.windows_process
@pytest.mark.parametrize("dimension", [2, 3])
def test_cli_services_restart_and_actual_p1_without_cloud(installation, cantilever, dimension):
    directory, url = installation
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
        "--solver",
        "native-3d",
        env={**os.environ, "FEA_INIT_DATABASE_URL": url},
    )
    assert initialized.returncode == 0, initialized.stdout + initialized.stderr
    assert url not in initialized.stdout + initialized.stderr
    token = json.loads((directory / "credential.json").read_text())
    origin = f"http://127.0.0.1:{port}"
    processes = []

    def start(component, suffix=""):
        marker = directory / (component + suffix + ".stop")
        output = (directory / (component + suffix + ".log")).open("wb")
        process = subprocess.Popen(
            [
                RUNTIME_PYTHON,
                "-I",
                "-m",
                "fea_backend.cli",
                component,
                "--env-file",
                str(directory / ".env"),
                "--stop-file",
                str(marker),
            ],
            cwd=ROOT,
            stdout=output,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        processes.append((process, marker, output))
        return process, marker

    def wait_ready(expected=200):
        until = time.monotonic() + 45
        while time.monotonic() < until:
            try:
                response = httpx.get(origin + "/api/v1/health/ready", timeout=3, trust_env=False)
                if response.status_code == expected:
                    return response.json()
            except httpx.TransportError:
                pass
            time.sleep(0.1)
        pytest.fail("Real CLI services did not reach requested readiness")

    try:
        start("serve")
        assert wait_ready(503)["checks"]["worker"] != "ok"
        with FEAClient(origin, token["token"]) as sdk:
            project = sdk.create_project(token["tenant_id"], "Actual installed CLI P1")
            binding = sdk.create_model(project.project_id, "Synthetic deployment beam", dimension)
            source = (
                cantilever
                if dimension == 2
                else CanonicalModel.model_validate(benchmark_model()).model_dump(mode="json")
            )
            revision = sdk.save_revision(
                project.project_id,
                binding.branch.branch_id,
                json.dumps(source),
                "canonical-si/1",
                branch_etag=binding.etag,
            )
            plan = sdk.create_plan(
                project.project_id,
                revision.revision.revision_id,
                PlanInput.model_validate(
                    {
                        "analysis": {
                            "kind": "linear_static",
                            "case_ids": ["case:1"],
                            "output_fields": ["nodal_translation"],
                            "wall_time_seconds": 120,
                            "memory_mib": 512,
                        }
                    }
                ),
            )
            job = sdk.submit(project.project_id, plan, idempotency_key="actual-deployment-test")
            start("scheduler", "-one")
            start("scheduler", "-two")
            worker, stop_worker = start("worker")
            assert wait_ready()["status"] == "ready"
            assert sdk.wait(project.project_id, job.job_id, timeout=60).state == "succeeded"
            overview = sdk.summary(project.project_id, job_id=job.job_id)
            rows = list(
                sdk.query_results(
                    project.project_id,
                    overview.result_id,
                    ResultQuery(
                        field="nodal_translation",
                        entity_ids=("node:2" if dimension == 2 else "node:j",),
                        components=("UY",),
                    ),
                )
            )
            inertia = 8.33e-6 if dimension == 2 else 8e-6
            assert rows[0].components[0] == pytest.approx(
                -1000 * 27 / (3 * 200e9 * inertia), rel=2e-11
            )
            resumed_plan = sdk.create_plan(
                project.project_id,
                revision.revision.revision_id,
                PlanInput.model_validate(
                    {
                        "analysis": {
                            "kind": "linear_static",
                            "case_ids": ["case:1"],
                            "output_fields": ["nodal_translation"],
                            "wall_time_seconds": 120,
                            "memory_mib": 512,
                        }
                    }
                ),
            )
            interrupted = sdk.submit(
                project.project_id, resumed_plan, idempotency_key="restart-active-attempt"
            )
            until = time.monotonic() + 15
            while (
                sdk.job(project.project_id, interrupted.job_id).state == "queued"
                and time.monotonic() < until
            ):
                time.sleep(0.02)
            stop_worker.touch()
            assert worker.wait(timeout=15) == 0
            assert sdk.job(project.project_id, interrupted.job_id).state in {
                "retry_wait",
                "succeeded",
            }
            assert wait_ready(503)["checks"]["worker"] == "unavailable"
            start("worker", "-restart")
            assert wait_ready()["status"] == "ready"
            assert sdk.job(project.project_id, job.job_id).state == "succeeded"
            assert sdk.wait(project.project_id, interrupted.job_id, timeout=60).state == "succeeded"
            doctor = cli("doctor", "--env-file", directory / ".env", "--check-services")
            assert doctor.returncode == 0 and token["token"] not in doctor.stdout
            (directory / "acceptance.json").write_text(
                json.dumps(
                    {
                        "dimension": dimension,
                        "initialized_without_cloud": True,
                        "two_scheduler_processes": True,
                        "first_job": str(job.job_id),
                        "recovered_job": str(interrupted.job_id),
                        "independent_tip_uy": rows[0].components[0],
                        "service_restart_readiness": True,
                        "doctor_services": json.loads(doctor.stdout)["services"],
                        "runtime_python": Path(RUNTIME_PYTHON).name,
                    }
                ),
                encoding="utf-8",
            )
    finally:
        for _, marker, _ in processes:
            marker.touch(exist_ok=True)
        for process, _, output in processes:
            try:
                assert process.wait(timeout=20) == 0
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)
                output.close()
