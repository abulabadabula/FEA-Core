"""Real PG Worker with an audited installed sparse child and actual OS limits."""

import json
import math
import os
import subprocess
from pathlib import Path
from uuid import UUID

import pytest

from fea_backend.domain.execution import PublishedModalResult
from fea_backend.domain.models import CanonicalModel
from fea_backend.solvers.native.advanced3d.common import source_hash
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from tests.contracts.test_modal_pipeline import modal_request
from tests.evidence import completion_evidence
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_r11_modal import assert_absent
from tests.integration.db.test_r11_modal import http as http
from tests.integration.db.test_r11_modal import jobs as jobs
from tests.integration.db.test_r11_modal import modal_store as modal_store
from tests.integration.db.test_r11_modal import pipeline as pipeline
from tests.integration.db.test_r11_modal import registry as registry
from tests.reliability.workers.test_process import wait_dead

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]
COUNT = 240


@pytest.fixture(scope="module")
def installed_runtime():
    executable = Path(os.environ["FEA_TEST_RUNTIME_PYTHON"]).resolve()
    value = json.loads(
        subprocess.check_output(
            [
                str(executable),
                "-I",
                "-c",
                "import json,fea_backend;from fea_backend.solvers.native.advanced3d.common "
                "import source_hash;print(json.dumps([fea_backend.__file__,source_hash()]))",
            ],
            text=True,
            timeout=30,
        )
    )
    assert "site-packages" in Path(value[0]).parts and value[1] == source_hash()
    return str(executable)


def axial_chain():
    doc = benchmark_model()
    doc["nodes"] = [dict(id=f"n{i}", coordinates=[3 * i / COUNT, 0, 0]) for i in range(COUNT + 1)]
    doc["elements"] = [
        dict(id=f"e{i}", kind="frame3d", node_ids=[f"n{i}", f"n{i + 1}"], section_id="sec:1")
        for i in range(COUNT)
    ]
    doc["supports"] = [dict(node_id="n0", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"])]
    doc["supports"] += [
        dict(node_id=f"n{i}", fixed_dofs=["UY", "UZ", "RX", "RY", "RZ"])
        for i in range(1, COUNT + 1)
    ]
    doc["loads"][0].update(target_id=f"n{COUNT}", force=[1000, 0, 0], moment=[0, 0, 0])
    return doc


@pytest.mark.parametrize("fault", ["success", "cancel", "output", "wall", "memory"])
def test_installed_sparse_worker_resources(
    http,
    pipeline,
    admin_engine,
    monkeypatch,
    installed_runtime,
    fault,
    verification=None,
    cancellation_phase="solving",
):
    import fea_backend.workers.runner.numerical as numerical
    import fea_backend.workers.runner.worker as runner

    client, headers, worker, app = http
    request = modal_request().model_dump(mode="json")
    request["settings"]["modal"]["settings"]["method"] = "reciprocal_sparse_coordinate/1"
    if verification is not None:
        request["settings"]["modal"]["settings"]["verification"] = verification
    request["settings"]["modal"]["mass"] = dict(
        nodal=[dict(node_id=f"n{i}", mass_kg=1000) for i in range(1, COUNT + 1)]
    )
    if fault == "wall":
        request["analysis"]["wall_time_seconds"] = 0.5
    if fault == "memory":
        request["analysis"]["memory_mib"] = 32
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(axial_chain()).model_dump(mode="json")
    )
    response = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=request),
    )
    assert response.status_code == 201, response.text
    plan = response.json()["plan"]
    assert plan["execution"]["modal"]["reduced_dofs"] == COUNT
    if verification is not None:
        assert plan["execution"]["modal"]["reference_version"] == verification
    created = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "r13-resource-" + fault},
        json=dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"]),
    )
    assert created.status_code == 202, created.text
    job = created.json()
    measured, phases, triggered = [], [], []
    run = numerical.run_process

    def installed(argv, directory, limits, cancel, tick):
        result = run((installed_runtime, *argv[1:]), directory, limits, cancel, tick)
        outcome = directory / "outcome.json"
        measured.append(
            dict(
                measurements=result.model_dump(mode="json"),
                limits=limits.model_dump(mode="json"),
                outcome=json.loads(outcome.read_text()) if outcome.exists() else None,
            )
        )
        wait_dead(result.pid)
        return result

    monkeypatch.setattr(numerical, "run_process", installed)
    execute = runner.execute

    def observed(context, directory, cancel, progress):
        assert (
            context.plan.execution.modal.analysis.settings.method
            == "reciprocal_sparse_coordinate/1"
        )

        def observe(event):
            progress(event)
            phases.append(event.phase)
            if fault == "cancel" and event.phase == cancellation_phase and not triggered:
                app.state.jobs.cancel(
                    pipeline[2][0], pipeline[3][0].project_id, UUID(job["job_id"])
                )
                triggered.append(cancellation_phase)

        return execute(context, directory, cancel, observe)

    monkeypatch.setattr(runner, "execute", observed)
    if fault == "output":
        worker.output_bytes = 1024
    value = worker.tick()
    reaped = worker.queue.reap(limit=100) if fault == "wall" else ()
    state = client.get(prefix + f"/analysis-jobs/{job['job_id']}", headers=headers[0]).json()
    if fault == "wall" and not measured:
        assert not isinstance(value, PublishedModalResult), value
        assert_absent(admin_engine, job["job_id"])
        assert state["state"] == "failed" and state["error_code"] == "WALL_TIME_LIMIT"
        (completion_evidence("R13") / "installed-resource-wall.json").write_text(
            json.dumps(
                dict(
                    fault=fault,
                    state=state["state"],
                    error_code=state["error_code"],
                    child_started=False,
                    requested_wall_seconds=0.5,
                    reaped_jobs=[str(job_id) for job_id in reaped],
                    scope=(
                        "Expired frozen deadline settled by the normal reaper before launch; "
                        "OS child cap tested separately"
                    ),
                    engineering_scale_qualified=False,
                ),
                indent=2,
            ),
            encoding="utf-8",
        )
        return
    assert len(measured) == 1
    measurements = measured[0]["measurements"]
    assert measurements["pid"] > 0 and measurements["isolation"] == "windows-job-object/1"
    expected, actual = None, None
    if fault == "success":
        assert isinstance(value, PublishedModalResult), value
        assert (
            value.header.normalization.summary.settings.method == "reciprocal_sparse_coordinate/1"
        )
        expected = [
            math.sqrt(4 * (200e9 * 0.01 * COUNT / 3) / 1000)
            * math.sin((2 * j - 1) * math.pi / (4 * COUNT + 2))
            / (2 * math.pi)
            for j in range(1, 4)
        ]
        actual = [m.frequency_hz for m in value.header.normalization.summary.modes]
        assert actual == pytest.approx(expected, rel=1e-9)
        assert value.header.normalization.quality.status == "passed"
        if verification is not None:
            report = value.header.normalization.quality
            assert report.reference_version == verification
            assert report.sparse_reference is not None
            assert report.sparse_reference.reduced_dofs == COUNT
            assert value.header.normalization.version == "native-modal-quality/1"
            response = client.get(
                prefix + f"/analysis-jobs/{job['job_id']}/modal-result", headers=headers[0]
            )
            assert response.status_code == 200, response.text
            assert response.headers["Cache-Control"] == "private, no-store"
            assert response.json()["provenance"]["quality"] == report.model_dump(mode="json")
    else:
        assert not isinstance(value, PublishedModalResult), value
        assert_absent(admin_engine, job["job_id"])
        if fault == "cancel":
            assert triggered == [cancellation_phase] and state["state"] == "cancelled"
            assert measurements["error_code"] == "CANCELLED"
        elif fault == "output":
            assert state["error_code"] == "OUTPUT_LIMIT"
        elif fault == "wall":
            assert state["error_code"] == "WALL_TIME_LIMIT"
            assert measurements["error_code"] == "WALL_TIME_LIMIT"
        else:
            assert state["error_code"] in ("OUT_OF_MEMORY", "PROCESS_CRASH")
        assert state["state"] in ("failed", "cancelled")
    (completion_evidence("R13") / f"installed-resource-{fault}.json").write_text(
        json.dumps(
            dict(
                fault=fault,
                installed_python=installed_runtime,
                reference_version=verification,
                quality=(
                    value.header.normalization.quality.model_dump(mode="json")
                    if isinstance(value, PublishedModalResult)
                    else None
                ),
                reduced_dofs=COUNT,
                elements=COUNT,
                measured=measured,
                phases=phases,
                triggered=triggered,
                state=state["state"],
                error_code=state.get("error_code"),
                expected_frequencies=expected,
                actual_frequencies=actual,
                engineering_scale_qualified=False,
            ),
            indent=2,
        ),
        encoding="utf-8",
    )
