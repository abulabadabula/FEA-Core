"""Effective stiffness and Timoshenko through actual PG/HTTP/isolated publication."""

import pytest

from fea_backend.domain.execution import PublishedResult
from fea_backend.domain.models import CanonicalModel
from fea_backend.solvers.native.connected3d.adapter import ENGINE, NativeConnected3DAdapter
from fea_backend.solvers.native.connected3d.effective_benchmarks import benchmark
from fea_backend.solvers.native.connected3d.verification import OUTPUTS, POLICY
from fea_backend.solvers.native.connected3d.version import ADAPTER_VERSION
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_native_plans import revision_bytes
from tests.integration.db.test_preprocessing import pipeline as pipeline
from tests.integration.db.test_spatial_connections_production import http as http
from tests.integration.db.test_spatial_connections_production import registry as registry

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize(
    "mode",
    (
        "modified",
        "uniform",
        "rigid-uniform",
        "wall",
        "Membrane",
        "Plate-Thin",
        "Shell-Thin",
        "Shell-Thick",
    ),
)
def test_effective_actual_publication_and_queries(http, pipeline, admin_engine, monkeypatch, mode):
    client, headers, worker, _ = http
    doc = benchmark(mode)
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(doc).model_dump(mode="json")
    )
    before = revision_bytes(admin_engine, revision)
    fields = OUTPUTS
    behaviors = {e["formulation"] for e in doc["elements"] if e["kind"] == "surface"}
    if behaviors:
        fields += ("shell_surface_stress",)
        if behaviors != {"Plate-Thin"}:
            fields += ("shell_membrane_force",)
        if behaviors != {"Membrane"}:
            fields += ("shell_bending_moment", "shell_shear_force")
    request = dict(
        analysis=dict(
            kind="linear_static",
            case_ids=["case:1"],
            output_fields=fields,
            wall_time_seconds=60,
            memory_mib=512,
        ),
        solver=dict(mode="auto", allowed_engines=[ENGINE]),
        settings=dict(compiler=POLICY.model_dump(mode="json"), postprocessing={}),
    )

    def prohibit(*args, **kwargs):
        raise AssertionError("HTTP planning must not solve")

    with monkeypatch.context() as guard:
        guard.setattr(NativeConnected3DAdapter, "prepare", prohibit)
        guard.setattr(NativeConnected3DAdapter, "solve", prohibit)
        response = client.post(
            prefix + "/analysis-plans",
            headers=headers[0],
            json=dict(revision_id=revision, request=request),
        )
    assert response.status_code == 201, response.text
    plan = response.json()["plan"]
    assert plan["solver"]["adapter_version"] == ADAPTER_VERSION
    body = dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"])
    auth = {**headers[0], "Idempotency-Key": "effective-" + mode}
    job = client.post(prefix + "/analysis-jobs", headers=auth, json=body)
    assert job.status_code == 202, job.text
    assert (
        client.post(prefix + "/analysis-jobs", headers=auth, json=body).json()["job_id"]
        == job.json()["job_id"]
    )
    result = worker.tick()
    assert isinstance(result, PublishedResult), result
    assert result.quality == "passed" and result.measurements.exit_code == 0
    base = prefix + f"/results/{result.result_id}"
    for field in ("shell_surface_stress",) if behaviors else ("member_displacement",):
        response = client.post(
            base + "/queries", headers=headers[0], json=dict(field=field, limit=100)
        )
        assert response.status_code == 200, response.text
        assert response.json()["rows"]
    assert revision_bytes(admin_engine, revision) == before
    assert client.get(base + "/summary", headers=headers[1]).status_code == 200
    assert client.get(base + "/summary", headers=headers[2]).status_code == 404
    assert client.get(base + "/summary").status_code == 401
