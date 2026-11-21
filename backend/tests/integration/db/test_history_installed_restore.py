"""Current wheel/CLI modal history, actual backup/restore and rotated reanalysis."""

import json
import os
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import select

from fea_backend.domain.contracts import AnalysisPlan
from fea_backend.domain.history_task import HistoryDependencyQuery, HistorySubmission
from fea_backend.domain.modal import ModalReferenceQuery
from fea_backend.domain.serialization import contract_hash
from fea_backend.infrastructure.db.mappings import CredentialRow
from fea_backend.infrastructure.identity.admin import write_private_file
from fea_backend.infrastructure.identity.tokens import token_digest
from fea_backend.solvers.native.advanced3d.common import source_hash
from tests.evidence import completion_evidence
from tests.integration.db.test_r11_modal import (
    http as http,
)
from tests.integration.db.test_r11_modal import (
    jobs as jobs,
)
from tests.integration.db.test_r11_modal import (
    modal_store as modal_store,
)
from tests.integration.db.test_r11_modal import (
    pipeline as pipeline,
)
from tests.integration.db.test_r11_modal import (
    registry as registry,
)
from tests.integration.db.test_r11_modal import (
    submit,
)
from tests.integration.db.test_r13_resources import installed_runtime as installed_runtime
from tests.integration.db.test_recovery import PG_BIN, empty_database
from tests.numerical.native3d.test_history_qualification import scalar_reference, settings

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]
BACKEND = Path(__file__).resolve().parents[3]


def test_installed_history_exact_restore_and_fresh_authority(
    http, pipeline, admin_engine, admin_url, app_url, queue_engine, tmp_path, installed_runtime
):
    client, headers, _, app = http
    prefix, _, payload, parent = submit(http, pipeline)
    runtime_root = Path(os.environ["FEA_HISTORY_INSTALLED_ROOT"]).resolve()
    wheel = runtime_root / "wheels/fea_backend-0.1.0-py3-none-any.whl"
    out = completion_evidence("R30")
    token = headers[0]["Authorization"].removeprefix("Bearer ")
    source_settings = app.state.settings
    env_values = dict(
        FEA_PROFILE="local",
        FEA_DATABASE_URL=app_url,
        FEA_WORKER_DATABASE_URL=queue_engine.url.render_as_string(hide_password=False),
        FEA_SOLVER_ALLOWLIST=json.dumps(["native-modal-3d"]),
        FEA_DATA_DIR=str(source_settings.data_dir),
        FEA_ARTIFACT_BACKEND="local",
        FEA_QUEUE_POLICY=source_settings.queue_policy.model_dump_json(),
        FEA_WORKER_PROCESSES="1",
        FEA_BLAS_THREADS="1",
    )
    private_env = tmp_path / "worker.env"
    write_private_file(
        private_env, "\n".join(f"{k}={json.dumps(v)}" for k, v in env_values.items()) + "\n"
    )

    def invoke(action, label, config):
        request = tmp_path / f"{label}-private.json"
        write_private_file(request, json.dumps(config))
        receipt = tmp_path / f"{label}.json"
        result = subprocess.run(
            [
                installed_runtime,
                "-I",
                str(BACKEND / "scripts/qualify_history_installed.py"),
                "--action",
                action,
                "--config",
                str(request),
                "--workspace",
                str(BACKEND.parent),
                "--wheel",
                str(wheel),
                "--expected-source",
                source_hash(),
                "--output",
                str(receipt),
            ],
            env={
                k: v
                for k, v in os.environ.items()
                if not k.startswith("FEA_") and k != "PYTHONPATH"
            },
            cwd=tmp_path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=240,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        diagnostic = result.stdout + result.stderr
        for secret in [token, app_url, admin_url, env_values["FEA_WORKER_DATABASE_URL"]]:
            diagnostic = diagnostic.replace(secret, "[REDACTED]")
        (out / f"{label}.log").write_text(diagnostic, encoding="utf-8")
        assert result.returncode == 0, diagnostic
        value = json.loads(receipt.read_text(encoding="utf-8"))
        assert value["status"] == "passed"
        (out / f"{label}.json").write_text(json.dumps(value, indent=2), encoding="utf-8")
        return value

    worker_config = dict(source_url=admin_url, env_file=str(private_env))
    record = invoke("worker", "installed-modal", worker_config)
    assert record["worker_cli_record"]["job_id"] == parent["job_id"]
    modal = client.get(
        prefix + f"/analysis-jobs/{parent['job_id']}/modal-result", headers=headers[0]
    )
    assert modal.status_code == 200, modal.text
    result_id = modal.json()["result_id"]
    base = prefix + "/results/" + result_id
    modal_summary = client.get(base + "/modal-summary", headers=headers[0]).json()
    frozen = AnalysisPlan.model_validate(payload).execution.modal
    request = settings(stride=7)
    query = HistoryDependencyQuery(
        settings=request,
        modal=ModalReferenceQuery(
            revision_id=modal.json()["revision_id"],
            input=frozen.analysis,
            input_hash=contract_hash(frozen),
            mass_hash=frozen.mass_hash,
            dependency_hash=frozen.modal_dependency_hash,
            compiled_hash=frozen.compiled_hash,
            mesh_hash=None,
            implementation_hash=frozen.runtime_source_hash,
        ),
    )
    response = client.post(
        base + "/history-review", headers=headers[0], json=query.model_dump(mode="json")
    )
    assert response.status_code == 200, response.text
    body = HistorySubmission(
        query=query,
        expected_review_hash=response.json()["review_hash"],
        wall_time_seconds=60,
        memory_mib=512,
    ).model_dump(mode="json")

    def admit(key):
        response = client.post(
            base + "/history-jobs", headers={**headers[0], "Idempotency-Key": key}, json=body
        )
        assert response.status_code == 202, response.text
        return response.json()["job"]["job_id"]

    job_id = admit("installed-history-completed")
    record = invoke("worker", "installed-history", worker_config)
    assert record["worker_cli_record"]["job_id"] == job_id
    endpoint = prefix + "/history-jobs/" + job_id
    status = client.get(endpoint, headers=headers[0]).json()
    assert status["job"]["state"] == "succeeded", status
    assert status["output"]["measurements"]["isolation"] == "windows-job-object/1"
    metadata = client.get(endpoint + "/metadata", headers=headers[0]).json()
    channel = next(
        i
        for i, c in enumerate(metadata["channels"])
        if (c["entity_id"], c["field"], c["component"]) == ("node:j", "nodal_displacement", "UY")
    )
    tip = metadata["dof_keys"].index(["node:j", "UY"])
    expected = scalar_reference(request)
    pages = []
    for field, index, column in [
        ("signed_responses", channel, 0),
        ("relative_accelerations", tip, 2),
        ("absolute_accelerations", tip, 3),
    ]:
        query_body = dict(field=field, entity_indices=[index], first_time_index=127, limit=128)
        response = client.post(endpoint + "/samples", headers=headers[0], json=query_body)
        assert response.status_code == 200, response.text
        for sample in response.json()["chunk"]["samples"]:
            assert sample["time_s"] == sample["time_index"] * request.grid.dt
            assert sample["values"][0] == pytest.approx(
                expected[sample["time_index"], column], rel=1e-9, abs=1e-11
            )
        assert response.json()["chunk"]["samples"][-1]["time_index"] == 260
        pages.append(dict(body=query_body, expected=response.json()))
    pending = admit("installed-history-old-authority")
    with admin_engine.connect() as conn:
        credential = conn.scalar(
            select(CredentialRow.id).where(CredentialRow.token_hash == token_digest(token))
        )
    with empty_database(admin_url) as target_url:
        restored = invoke(
            "restore",
            "installed-restore",
            dict(
                source_url=admin_url,
                target_url=target_url,
                archive=str(tmp_path / "archive"),
                destination=str(tmp_path / "restored"),
                pg_bin=str(PG_BIN.resolve()),
                credential_id=str(credential),
                old_token=token,
                prefix=prefix,
                modal_result_id=result_id,
                modal_summary=modal_summary,
                history_id=job_id,
                history_status=status,
                metadata=metadata,
                pages=pages,
                pending_id=pending,
                query=query.model_dump(mode="json"),
                settings=dict(
                    profile="local",
                    data_dir=str(source_settings.data_dir),
                    solver_allowlist=["native-modal-3d"],
                    artifact_backend="local",
                    queue_policy=source_settings.queue_policy.model_dump(mode="json"),
                    artifact_max_bytes=source_settings.artifact_max_bytes,
                    analysis_wall_time_seconds=source_settings.analysis_wall_time_seconds,
                    analysis_memory_mib=source_settings.analysis_memory_mib,
                    analysis_max_dofs=source_settings.analysis_max_dofs,
                ),
            ),
        )
        assert restored["exact_slice_readbacks"] == 3 and restored["fresh_authority_reanalysis"]
        assert (
            client.get(
                prefix + "/history-jobs/" + restored["fresh_job_id"], headers=headers[0]
            ).status_code
            == 404
        )
    assert client.get("/api/v1/auth/me", headers=headers[0]).status_code == 200
    original = client.get(prefix + "/history-jobs/" + pending, headers=headers[0]).json()
    assert original["job"]["state"] == "queued" and original["job"]["attempt_count"] == 0
    assert client.get(endpoint, headers=headers[0]).json() == status
    (out / "independent-readbacks.json").write_text(
        json.dumps(
            dict(
                metadata=metadata,
                pages=pages,
                source_unchanged=True,
                oracle="Independent scalar physical oscillator/trapezoidal state-space solve",
            ),
            indent=2,
        ),
        encoding="utf-8",
    )
