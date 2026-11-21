"""One sequential installed CLI/PG restore run across the five selected S3 profiles."""

import json
import math
import os
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.db.mappings import ArtifactRow, CredentialRow
from fea_backend.infrastructure.identity.admin import write_private_file
from fea_backend.infrastructure.identity.tokens import token_digest
from fea_backend.solvers.native.advanced3d.common import source_hash
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from tests.evidence import completion_evidence
from tests.integration.db.test_r13_resources import installed_runtime as installed_runtime
from tests.integration.db.test_r16_limits import scope
from tests.integration.db.test_r18_material_static import definition as hinge_definition
from tests.integration.db.test_r19_layers import scope as layer_scope
from tests.integration.db.test_r20_direct import (
    definition as direct_definition,
)
from tests.integration.db.test_r20_direct import (
    direct_http as direct_http,
)
from tests.integration.db.test_r20_direct import (
    direct_store as direct_store,
)
from tests.integration.db.test_r20_direct import (
    jobs as jobs,
)
from tests.integration.db.test_r20_direct import (
    pipeline as pipeline,
)
from tests.integration.db.test_r20_direct import (
    registry as registry,
)
from tests.integration.db.test_recovery import PG_BIN, empty_database
from tests.numerical.native3d.test_advanced3d import column
from tests.numerical.native3d.test_hinge_qualification import (
    document as hinge_document,
)
from tests.numerical.native3d.test_hinge_qualification import (
    settings as hinge_settings,
)
from tests.numerical.native3d.test_layered_qualification import (
    definition as layer_definition,
)
from tests.numerical.native3d.test_layered_qualification import (
    document as layer_document,
)
from tests.numerical.native3d.test_layered_qualification import (
    settings as layer_settings,
)
from tests.numerical.native3d.test_layered_qualification import (
    uniaxial_path,
)
from tests.numerical.native3d.test_unilateral_qualification import canonical

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]
BACKEND = Path(__file__).resolve().parents[3]


def post(route, **body):
    return dict(method="POST", route=route, body=body)


def profiles():
    axial_doc, axial = canonical()
    axial_success = axial.model_dump(mode="json")
    axial_failure = {
        **axial_success,
        "assignments": [dict(element_id="e0", behavior="tension_only")],
    }
    yield dict(
        label="pdelta",
        route="pdelta",
        document=column(12, 15000),
        success=dict(settings=dict(case_ids=["case:1"])),
        failure=dict(settings=dict(case_ids=["case:1"], load_steps=1, max_iterations=2)),
        error="PDELTA_NONCONVERGENCE",
        queries=[
            post("responses", case_id="case:1", limit=200),
            post("iterations", case_id="case:1", limit=200),
            post("deformation", case_id="case:1"),
        ],
    )
    yield dict(
        label="axial",
        route="axial",
        document=axial_doc,
        success=dict(settings=axial_success),
        failure=dict(settings=axial_failure),
        error="UNILATERAL_MECHANISM",
        queries=[post(r, case_id="case:1", limit=100) for r in ["states", "dofs", "transitions"]],
    )
    yield dict(
        label="hinge",
        route="material-static",
        document=hinge_document(),
        success=dict(definition=hinge_definition(hinge_settings()).model_dump(mode="json")),
        failure=dict(
            definition=hinge_definition(hinge_settings(newton=dict(max_iterations=2))).model_dump(
                mode="json"
            )
        ),
        error="NONLINEAR_NONCONVERGENCE",
        queries=[
            post("path", monitor_node="node:j", monitor_dof="UY"),
            *[post(r, step=1) for r in ["dofs", "hinges", "iterations"]],
        ],
    )
    yield dict(
        label="layers",
        route="material-static",
        document=layer_document(),
        success=dict(definition=layer_definition(layer_settings()).model_dump(mode="json")),
        failure=dict(
            definition=layer_definition(layer_settings(newton=dict(max_iterations=2))).model_dump(
                mode="json"
            )
        ),
        error="NONLINEAR_NONCONVERGENCE",
        queries=[
            post("path", monitor_node="n1", monitor_dof="UX"),
            post("layers", step=4, element_id="shell", limit=50),
            post("layers", step=4, element_id="shell", offset=50, limit=50),
            post("dofs", step=4),
            post("iterations", step=4),
        ],
    )
    yield dict(
        label="direct",
        route="direct-history",
        document=benchmark_model(),
        success=dict(definition=direct_definition()),
        failure=dict(definition=direct_definition(True)),
        error="NONLINEAR_NONCONVERGENCE",
        queries=[
            dict(method="GET", route="metadata"),
            post("channel", node_id="node:j", dof="UY", field="displacements", limit=17),
            post("channel", node_id="node:j", dof="UY", field="displacements", offset=17, limit=17),
            post("peak", node_id="node:j", dof="UY", field="displacements"),
            post("hinges", sample_index=27),
            post("motion", offset=16, limit=4),
        ],
    )


def independent_values(label, queries):
    pages = [q["expected"] for q in queries]
    if label == "axial":
        assert pages[0]["rows"][0]["axial_force_n"] == pytest.approx(-10, abs=1e-12)
        tip = next(r for r in pages[1]["rows"] if (r["node_id"], r["dof"]) == ("n1", "UX"))
        assert tip["displacement"] == pytest.approx(-10 * 3 / (200e9 * 0.01), abs=1e-18)
    elif label == "hinge":
        for row in pages[0]["rows"]:
            force = row["target"]
            rotation = (
                3 * force / 1e7 if 3 * force <= 1000 else 0.0001 + (3 * force - 1000) / (1e7 * 0.02)
            )
            assert row["monitor_displacement"] == pytest.approx(
                force * 27 / (3 * 200e9 * 8e-6) + 3 * rotation, rel=1e-9, abs=1e-13
            )
    elif label == "layers":
        stress, plastic, accumulated = uniaxial_path(layer_settings().targets)[-1]
        rows = pages[1]["rows"] + pages[2]["rows"]
        assert len(rows) == 72
        for row in rows:
            assert row["stress"] == pytest.approx([stress, 0, 0], abs=1e-7)
            assert row["equivalent_plastic_strain"] == pytest.approx(accumulated, abs=1e-11)
    elif label == "direct":
        omega = math.sqrt(1 / (1000 * (27 / (3 * 200e9 * 8e-6) + 9 / 1e7)))
        phase = 2 * math.atan(omega * 0.01 / 2)
        for page in pages[1:3]:
            for row in page["rows"]:
                expected = -2 / omega**2 * (1 - math.cos(row["step"] * phase))
                assert row["value"] == pytest.approx(expected, rel=1e-10, abs=1e-13)


def test_current_installed_s3_results_diagnostics_restore_and_authority(
    direct_http,
    pipeline,
    admin_engine,
    admin_url,
    app_url,
    queue_engine,
    tmp_path,
    installed_runtime,
):
    client, headers, _, app = direct_http
    token = headers[0]["Authorization"].removeprefix("Bearer ")
    runtime_root = Path(os.environ["FEA_S3_INSTALLED_ROOT"]).resolve()
    wheel = runtime_root / "wheels/fea_backend-0.1.0-py3-none-any.whl"
    out = completion_evidence("R30")
    settings = app.state.settings
    private_env = tmp_path / "worker.env"
    env_values = dict(
        FEA_PROFILE="local",
        FEA_DATABASE_URL=app_url,
        FEA_WORKER_DATABASE_URL=queue_engine.url.render_as_string(hide_password=False),
        FEA_SOLVER_ALLOWLIST=json.dumps(["native-connected-3d"]),
        FEA_DATA_DIR=str(settings.data_dir),
        FEA_ARTIFACT_BACKEND="local",
        FEA_QUEUE_POLICY=settings.queue_policy.model_dump_json(),
        FEA_WORKER_PROCESSES="1",
        FEA_BLAS_THREADS="1",
    )
    write_private_file(
        private_env, "\n".join(f"{k}={json.dumps(v)}" for k, v in env_values.items()) + "\n"
    )

    def invoke(action, config):
        request, receipt = tmp_path / f"{action}-private.json", tmp_path / f"{action}.json"
        write_private_file(request, json.dumps(config))
        result = subprocess.run(
            [
                installed_runtime,
                "-I",
                str(BACKEND / "scripts/qualify_s3_installed.py"),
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
            cwd=tmp_path,
            env={
                k: v
                for k, v in os.environ.items()
                if not k.startswith("FEA_") and k != "PYTHONPATH"
            },
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=240,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        diagnostic = result.stdout + result.stderr
        for secret in [token, app_url, admin_url, env_values["FEA_WORKER_DATABASE_URL"]]:
            diagnostic = diagnostic.replace(secret, "[REDACTED]")
        (out / f"installed-{action}.log").write_text(diagnostic, encoding="utf-8")
        assert result.returncode == 0, diagnostic
        value = json.loads(receipt.read_text())
        assert value["status"] == "passed"
        (out / f"installed-{action}.json").write_text(json.dumps(value, indent=2), encoding="utf-8")
        return value

    readbacks, job_ids = [], []
    for profile in profiles():
        prefix, url = (layer_scope if profile["label"] == "layers" else scope)(
            direct_http, pipeline, profile["document"]
        )
        for finish in ("success", "failure"):
            review_url = url + "/" + profile["route"] + "-review"
            submit_url = url + "/" + profile["route"] + "-jobs"
            review_body = dict(**profile[finish], wall_time_seconds=60, memory_mib=512)
            response = client.post(review_url, headers=headers[0], json=review_body)
            assert response.status_code == 200, response.text
            review = response.json()
            assert review["task"] is not None and not review["issues"], review
            body = dict(task=review["task"], expected_review_hash=review["review_hash"])
            response = client.post(
                submit_url, headers={**headers[0], "Idempotency-Key": uuid4().hex}, json=body
            )
            assert response.status_code == 202, response.text
            job_id = response.json()["job"]["job_id"]
            job_ids.append(job_id)
            readbacks.append(
                dict(
                    label=profile["label"] + "-" + finish,
                    profile=profile["label"],
                    endpoint=prefix + "/" + profile["route"] + "-jobs/" + job_id,
                    review_url=review_url,
                    submit_url=submit_url,
                    review_body=review_body,
                    submission=body,
                    query_specs=profile["queries"],
                    error=profile["error"],
                )
            )
    worker = invoke(
        "worker", dict(source_url=admin_url, env_file=str(private_env), job_ids=job_ids)
    )
    assert len(worker["worker_cli_records"]) == 10
    pending = []
    for case in readbacks:
        response = client.get(case["endpoint"], headers=headers[0])
        assert response.status_code == 200
        status = response.json()
        case["status"] = status
        case["queries"] = []
        assert status["job"]["reserved_ms"] == 0 and status["job"]["attempt_count"] == 1
        success = case["label"].endswith("-success")
        assert status["job"]["state"] == ("succeeded" if success else "failed"), status
        if success:
            assert status["output"]["measurements"]["isolation"] == "windows-job-object/1"
            assert status.get("diagnostic") is None
        else:
            assert status["output"] is None and status["job"]["error_code"] == case["error"], status
            assert status["diagnostic"] is not None
            assert (
                status["diagnostic"]["report"]["diagnostic"]["state_policy"]
                == "uncommitted_trial_discarded"
            )
        for query in case["query_specs"] if success else case["query_specs"][:1]:
            response = client.request(
                query["method"],
                case["endpoint"] + "/" + query["route"],
                headers=headers[0],
                **({"json": query["body"]} if query["method"] == "POST" else {}),
            )
            assert response.status_code == 200 if success else response.status_code >= 400, (
                response.text
            )
            case["queries"].append(
                dict(**query, status_code=response.status_code, expected=response.json())
            )
        if success:
            independent_values(case["profile"], case["queries"])
            response = client.post(
                case["submit_url"],
                json=case["submission"],
                headers={**headers[0], "Idempotency-Key": uuid4().hex},
            )
            assert response.status_code == 202, response.text
            pending.append(
                case["endpoint"].rsplit("/", 1)[0] + "/" + response.json()["job"]["job_id"]
            )
        else:
            with admin_engine.connect() as conn:
                assert (
                    conn.scalar(
                        select(func.count())
                        .select_from(ArtifactRow)
                        .where(
                            ArtifactRow.job_id == status["job"]["job_id"],
                            ArtifactRow.state == "published",
                        )
                    )
                    == 0
                )
    with admin_engine.connect() as conn:
        credential = conn.scalar(
            select(CredentialRow.id).where(CredentialRow.token_hash == token_digest(token))
        )
        inventory(conn, app.state.artifacts.store.store_id, code="BACKUP_INVALID")
    with empty_database(admin_url) as target_url:
        restored = invoke(
            "restore",
            dict(
                source_url=admin_url,
                target_url=target_url,
                archive=str(tmp_path / "archive"),
                destination=str(tmp_path / "restored"),
                pg_bin=str(PG_BIN.resolve()),
                credential_id=str(credential),
                old_token=token,
                readbacks=readbacks,
                pending=pending,
                settings=dict(
                    profile="local",
                    data_dir=str(settings.data_dir),
                    solver_allowlist=["native-connected-3d"],
                    artifact_backend="local",
                    queue_policy=settings.queue_policy.model_dump(mode="json"),
                    artifact_max_bytes=settings.artifact_max_bytes,
                    analysis_wall_time_seconds=settings.analysis_wall_time_seconds,
                    analysis_memory_mib=settings.analysis_memory_mib,
                    analysis_max_dofs=settings.analysis_max_dofs,
                ),
            ),
        )
        assert (
            restored["exact_original_statuses"] == 10 and restored["failed_diagnostics_exact"] == 5
        )
        assert len(restored["fresh_authority_jobs"]) == 5 and restored["pending_count"] == 5
        for fresh in restored["fresh_authority_jobs"]:
            assert client.get(fresh["endpoint"], headers=headers[0]).status_code == 404
    assert client.get("/api/v1/auth/me", headers=headers[0]).status_code == 200
    for case in readbacks:
        assert client.get(case["endpoint"], headers=headers[0]).json() == case["status"]
    for endpoint in pending:
        status = client.get(endpoint, headers=headers[0]).json()
        assert status["job"]["state"] == "queued" and status["job"]["attempt_count"] == 0
    (out / "source-readbacks.json").write_text(
        json.dumps(dict(readbacks=readbacks, source_unchanged=True), indent=2), encoding="utf-8"
    )
