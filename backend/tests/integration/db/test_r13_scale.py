"""Actual installed full sparse path; measured success and bounded capacity refusal."""

import json
from time import perf_counter
from uuid import UUID

import pytest

from fea_backend.domain.execution import PublishedModalResult
from fea_backend.domain.models import CanonicalModel
from tests.contracts.test_modal_pipeline import modal_request
from tests.evidence import completion_evidence
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_r11_modal import assert_absent
from tests.integration.db.test_r13_resources import (
    http as http,
)
from tests.integration.db.test_r13_resources import (
    installed_runtime as installed_runtime,
)
from tests.integration.db.test_r13_resources import (
    jobs as jobs,
)
from tests.integration.db.test_r13_resources import (
    modal_store as modal_store,
)
from tests.integration.db.test_r13_resources import (
    pipeline as pipeline,
)
from tests.integration.db.test_r13_resources import (
    registry as registry,
)
from tests.r13_scale_cases import TOTAL_MASS, document, expected, mass
from tests.reliability.workers.test_process import wait_dead

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize(
    "count,scenario",
    [
        (64, "success"),
        (240, "success"),
        (480, "capacity"),
        (240, "wall"),
        (240, "cancel"),
    ],
)
def test_installed_complete_sparse_scale(
    http, pipeline, admin_engine, monkeypatch, installed_runtime, count, scenario
):
    import fea_backend.workers.runner.numerical as numerical
    import fea_backend.workers.runner.worker as runner

    client, headers, worker, app = http
    request = modal_request().model_dump(mode="json")
    request["settings"]["modal"]["settings"].update(
        method="reciprocal_sparse_coordinate/1", verification="sparse_inertia/1"
    )
    request["settings"]["modal"]["mass"] = mass(count)
    if scenario == "wall":
        request["analysis"]["wall_time_seconds"] = 30
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(document(count)).model_dump(mode="json")
    )
    planned = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=request),
    )
    assert planned.status_code == 201, planned.text
    plan = planned.json()["plan"]
    frozen = plan["execution"]["modal"]
    assert frozen["reduced_dofs"] == count and frozen["reference_version"] == "sparse_inertia/1"
    created = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": f"r13-scale-{count}-{scenario}"},
        json=dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"]),
    )
    assert created.status_code == 202, created.text
    job = created.json()
    phases, processes, cancelled = [], [], []
    start = perf_counter()
    run = numerical.run_process

    def installed(argv, directory, limits, cancel, tick):
        result = run((installed_runtime, *argv[1:]), directory, limits, cancel, tick)
        wait_dead(result.pid)
        outcome = directory / "outcome.json"
        processes.append(
            dict(
                measurements=result.model_dump(mode="json"),
                limits=limits.model_dump(mode="json"),
                outcome=json.loads(outcome.read_bytes()) if outcome.exists() else None,
            )
        )
        return result

    monkeypatch.setattr(numerical, "run_process", installed)
    execute = runner.execute

    def observe(context, directory, cancel, progress):
        def event(value):
            progress(value)
            phases.append(dict(phase=value.phase, elapsed_seconds=perf_counter() - start))
            if scenario == "cancel" and value.phase == "postprocessing" and not cancelled:
                app.state.jobs.cancel(
                    pipeline[2][0], pipeline[3][0].project_id, UUID(job["job_id"])
                )
                cancelled.append("postprocessing")

        return execute(context, directory, cancel, event)

    monkeypatch.setattr(runner, "execute", observe)
    value = worker.tick()
    # A frozen deadline can also expire the lease. Settle through the real reaper.
    reaped = worker.queue.reap(limit=100)
    state = client.get(prefix + f"/analysis-jobs/{job['job_id']}", headers=headers[0]).json()
    published = isinstance(value, PublishedModalResult)
    analytic = expected(count)
    receipt = dict(
        count=count,
        scenario=scenario,
        total_mass_kg=TOTAL_MASS,
        installed_python=installed_runtime,
        plan=plan,
        job=job,
        phases=phases,
        processes=processes,
        elapsed_seconds=perf_counter() - start,
        state=state,
        published=published,
        reaped=[str(v) for v in reaped],
        expected=analytic,
        engineering_scale_qualified=False,
        header=value.header.model_dump(mode="json") if published else None,
    )
    # Write before assertions so failed/limited trials remain reviewable.
    (completion_evidence("R13") / f"scale-{count}-{scenario}.json").write_text(
        json.dumps(receipt, indent=2), encoding="utf-8"
    )
    assert len(processes) == 1 and processes[0]["measurements"]["pid"] > 0
    assert processes[0]["measurements"]["isolation"] == "windows-job-object/1"
    assert processes[0]["limits"]["wall_seconds"] <= (30 if scenario == "wall" else 60)
    if scenario == "cancel":
        assert cancelled == ["postprocessing"]
        assert (
            state["state"] == "cancelled"
            and processes[0]["measurements"]["error_code"] == "CANCELLED"
        )
    elif (
        scenario == "capacity"
        and not published
        and state["error_code"] == "MODAL_SPARSE_REFERENCE_UNRESOLVED"
    ):
        # A capacity probe must preserve numerical uncertainty as a refusal;
        # it is not evidence that this matrix size is supported.
        assert state["state"] == "failed"
        assert any(v["phase"] == "postprocessing" for v in phases)
        assert processes[0]["measurements"]["error_code"] is None
        assert processes[0]["outcome"] == dict(
            status="failed", error_code="MODAL_SPARSE_REFERENCE_UNRESOLVED"
        )
    elif scenario in ("wall", "capacity") and not published:
        assert state["state"] == "failed" and state["error_code"] == "WALL_TIME_LIMIT", state
        if processes[0]["measurements"]["error_code"] is None:
            # The child may finish inside its cap while parent validation and
            # publication exhaust the frozen job deadline. Never forge a lease
            # or label this as an OS timeout: require the actual queue reaper.
            assert UUID(job["job_id"]) in reaped
            assert processes[0]["measurements"]["exit_code"] == 0
            outcome = processes[0]["outcome"]
            assert outcome["status"] == "completed" or (
                scenario == "capacity"
                and outcome["status"] == "failed"
                and outcome["error_code"] == "MODAL_SPARSE_REFERENCE_UNRESOLVED"
            )
        else:
            assert processes[0]["measurements"]["error_code"] == "WALL_TIME_LIMIT"
        assert any(v["phase"] == "solving" for v in phases)
    else:
        assert published, value
    if not published:
        assert_absent(admin_engine, job["job_id"])
        return
    summary, report = value.header.normalization.summary, value.header.normalization.quality
    assert state["state"] == "succeeded" and report.status == "passed"
    assert report.reference_version == "sparse_inertia/1"
    assert report.sparse_reference.reduced_dofs == count
    assert report.sparse_reference.finite_modes == count
    assert report.sparse_reference.factorizations <= 67
    for actual, exact in zip(summary.modes, analytic, strict=True):
        assert actual.frequency_hz == pytest.approx(exact["frequency_hz"], rel=1e-9)
        assert actual.modal_mass_kg == pytest.approx(exact["modal_mass_kg"], rel=1e-8)
        # Equal absolute shape maxima can choose opposite valid global signs.
        assert abs(actual.participation_xyz[0]) == pytest.approx(
            abs(exact["participation_x"]), rel=1e-8
        )
        assert actual.effective_mass_xyz_kg[0] == pytest.approx(
            exact["effective_mass_x_kg"], rel=1e-8
        )
    assert summary.direction_mass[0].accessible_mass_kg == pytest.approx(TOTAL_MASS, rel=1e-9)
    response = client.get(
        prefix + f"/analysis-jobs/{job['job_id']}/modal-result", headers=headers[0]
    )
    assert response.status_code == 200 and response.headers["Cache-Control"] == "private, no-store"
    shape_errors = []
    for mode, exact in zip(summary.modes, analytic, strict=True):
        rows, offset = [], 0
        for _ in range(6):
            response = client.post(
                prefix + f"/results/{value.header.manifest.result_id}/modal-shapes",
                headers=headers[0],
                json=dict(mode_id=mode.mode_id, offset=offset, limit=1000),
            )
            assert response.status_code == 200, response.text
            assert response.headers["Cache-Control"] == "private, no-store"
            page = response.json()
            rows.extend(page["rows"])
            offset = page["next_offset"]
            if offset is None:
                break
        assert offset is None and len(rows) == (count + 1) * 6
        values = {(row["node_id"], row["dof"]): row["amplitude"] for row in rows}
        actual_shape = [values[(f"n{i}", "UX")] for i in range(1, count + 1)]
        sign = (
            1 if sum(a * b for a, b in zip(actual_shape, exact["shape"], strict=True)) > 0 else -1
        )
        target = [sign * v for v in exact["shape"]]
        assert actual_shape == pytest.approx(target, rel=1e-8, abs=1e-9)
        assert all(
            abs(v) < 1e-12 for (node, dof), v in values.items() if dof != "UX" or node == "n0"
        )
        shape_errors.append(max(abs(a - b) for a, b in zip(actual_shape, target, strict=True)))
    receipt["shape_max_absolute_errors"] = shape_errors
    receipt["frequency_relative_errors"] = [
        abs(a.frequency_hz / e["frequency_hz"] - 1)
        for a, e in zip(summary.modes, analytic, strict=True)
    ]
    receipt["continuum_relative_errors"] = [
        abs(a.frequency_hz / e["continuum_frequency_hz"] - 1)
        for a, e in zip(summary.modes, analytic, strict=True)
    ]
    (completion_evidence("R13") / f"scale-{count}-{scenario}.json").write_text(
        json.dumps(receipt, indent=2), encoding="utf-8"
    )
