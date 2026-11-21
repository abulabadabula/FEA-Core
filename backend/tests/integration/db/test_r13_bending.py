"""Installed physical bending rotations: explicit verification and safe refusal."""

import json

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
from tests.r13_bending_cases import TOTAL_MASS, check_modes, document, mass
from tests.reliability.workers.test_process import wait_dead

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize(
    "count,verification,expected_error",
    [
        (8, "sparse_inertia/1", None),
        (32, "dense_spectral/1", None),
        (16, "sparse_inertia/1", None),
        (64, "sparse_inertia/1", "SPARSE_MODAL_RESIDUAL"),
    ],
)
def test_installed_bending_rotation_and_refusal(
    http,
    pipeline,
    admin_engine,
    monkeypatch,
    installed_runtime,
    count,
    verification,
    expected_error,
):
    import fea_backend.workers.runner.numerical as numerical

    client, headers, worker, _ = http
    request = modal_request().model_dump(mode="json")
    request["settings"]["modal"]["settings"].update(
        modes=3, method="reciprocal_sparse_coordinate/1", verification=verification
    )
    request["settings"]["modal"]["mass"] = mass(count)
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(document(count)).model_dump(mode="json")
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
        headers={**headers[0], "Idempotency-Key": f"r13-bending-{count}"},
        json=dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"]),
    )
    assert response.status_code == 202, response.text
    job = response.json()
    processes = []
    run = numerical.run_process

    def installed(argv, directory, limits, cancel, tick):
        result = run((installed_runtime, *argv[1:]), directory, limits, cancel, tick)
        wait_dead(result.pid)
        processes.append(
            dict(measurements=result.model_dump(mode="json"), limits=limits.model_dump(mode="json"))
        )
        return result

    monkeypatch.setattr(numerical, "run_process", installed)
    result = worker.tick()
    worker.queue.reap(limit=100)
    state = client.get(prefix + f"/analysis-jobs/{job['job_id']}", headers=headers[0]).json()
    published = isinstance(result, PublishedModalResult)
    receipt = dict(
        stations=count,
        request=request,
        plan=plan,
        state=state,
        published=published,
        installed_python=installed_runtime,
        processes=processes,
        header=result.header.model_dump(mode="json") if published else None,
    )
    path = completion_evidence("R13") / f"installed-bending-{count}.json"
    path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    assert len(processes) == 1
    assert processes[0]["measurements"]["isolation"] == "windows-job-object/1"
    assert processes[0]["limits"]["wall_seconds"] <= 60
    assert processes[0]["limits"]["memory_mib"] == 512
    if expected_error:
        assert not published and state["state"] == "failed", state
        assert state["error_code"] == expected_error
        assert_absent(admin_engine, job["job_id"])
        return
    assert published and state["state"] == "succeeded", state
    summary, quality = result.header.normalization.summary, result.header.normalization.quality
    assert quality.status == "passed" and quality.reference_version == verification
    assert summary.settings.method == "reciprocal_sparse_coordinate/1"
    d = summary.solver_diagnostics
    assert d.version == plan["execution"]["modal"]["solver_diagnostics_version"]
    assert d.finite_modes == d.massless_dofs == count and d.reduced_dofs == 2 * count
    assert summary.direction_mass[1].accessible_mass_kg == pytest.approx(TOTAL_MASS, rel=1e-9)
    rows = {}
    for mode in summary.modes:
        response = client.post(
            prefix + f"/results/{result.header.manifest.result_id}/modal-shapes",
            headers=headers[0],
            json=dict(mode_id=mode.mode_id, offset=0, limit=1000),
        )
        assert response.status_code == 200, response.text
        assert response.headers["Cache-Control"] == "private, no-store"
        page = response.json()
        assert page["next_offset"] is None
        rows[mode.mode_id] = page["rows"]
    receipt["analytic_checks"] = check_modes(count, summary.modes, rows)
    receipt["shape_rows_read"] = sum(len(v) for v in rows.values())
    path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
