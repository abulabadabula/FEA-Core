"""Actual installed coupled/repeated-root quality, publication and protected shapes."""

import json
from time import perf_counter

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
from tests.r13_coupled_cases import TOTAL_MASS, check_modes, document, mass
from tests.reliability.workers.test_process import wait_dead

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize(
    "kind,count,coupled,modes",
    [
        ("coupled", 80, True, 4),
        ("repeated", 120, False, 4),
        ("truncated", 120, False, 1),
    ],
)
def test_installed_coupled_scale(
    http, pipeline, admin_engine, monkeypatch, installed_runtime, kind, count, coupled, modes
):
    import fea_backend.workers.runner.numerical as numerical
    import fea_backend.workers.runner.worker as runner

    client, headers, worker, app = http
    request = modal_request().model_dump(mode="json")
    request["settings"]["modal"]["settings"].update(
        modes=modes, method="reciprocal_sparse_coordinate/1", verification="sparse_inertia/1"
    )
    request["settings"]["modal"]["mass"] = mass(count)
    prefix, revision = save(
        http,
        pipeline,
        CanonicalModel.model_validate(document(count, coupled)).model_dump(mode="json"),
    )
    response = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=request),
    )
    assert response.status_code == 201, response.text
    plan = response.json()["plan"]
    assert plan["execution"]["modal"]["reduced_dofs"] == 2 * count
    response = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "r13-coupled-" + kind},
        json=dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"]),
    )
    assert response.status_code == 202, response.text
    job = response.json()
    processes = []
    phases = []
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

        return execute(context, directory, cancel, event)

    monkeypatch.setattr(runner, "execute", observe)
    result = worker.tick()
    reaped = worker.queue.reap(limit=100)
    state = client.get(prefix + f"/analysis-jobs/{job['job_id']}", headers=headers[0]).json()
    published = isinstance(result, PublishedModalResult)
    receipt = dict(
        kind=kind,
        stations_per_chain=count,
        reduced_dofs=2 * count,
        total_mass_kg=TOTAL_MASS,
        request=request,
        plan=plan,
        job=job,
        state=state,
        published=published,
        processes=processes,
        phases=phases,
        reaped=[str(v) for v in reaped],
        installed_python=installed_runtime,
        engineering_scale_qualified=False,
        header=result.header.model_dump(mode="json") if published else None,
    )
    path = completion_evidence("R13") / f"coupled-{kind}.json"
    path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    assert len(processes) == 1 and processes[0]["measurements"]["pid"] > 0
    assert processes[0]["measurements"]["isolation"] == "windows-job-object/1"
    assert (
        processes[0]["limits"]["wall_seconds"] <= 60 and processes[0]["limits"]["memory_mib"] == 512
    )
    if kind == "truncated":
        assert not published and state["state"] == "failed", state
        assert state["error_code"] == "MODAL_REPEATED_GROUP_TRUNCATED"
        assert_absent(admin_engine, job["job_id"])
        return
    assert published, result
    summary = result.header.normalization.summary
    report = result.header.normalization.quality
    assert state["state"] == "succeeded" and report.status == "passed"
    assert (
        report.reference_version == "sparse_inertia/1"
        and report.sparse_reference.finite_modes == 2 * count
    )
    rows = {}
    for mode in summary.modes:
        rows[mode.mode_id] = []
        offset = 0
        for _ in range(6):
            response = client.post(
                prefix + f"/results/{result.header.manifest.result_id}/modal-shapes",
                headers=headers[0],
                json=dict(mode_id=mode.mode_id, offset=offset, limit=1000),
            )
            assert response.status_code == 200, response.text
            assert response.headers["Cache-Control"] == "private, no-store"
            page = response.json()
            rows[mode.mode_id].extend(page["rows"])
            offset = page["next_offset"]
            if offset is None:
                break
        assert offset is None and len(rows[mode.mode_id]) == 12 * (count + 1)
    receipt["analytic_checks"] = check_modes(count, coupled, summary.modes, rows)
    receipt["shape_rows_read"] = sum(len(v) for v in rows.values())
    assert summary.direction_mass[0].accessible_mass_kg == pytest.approx(TOTAL_MASS, rel=1e-9)
    path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
