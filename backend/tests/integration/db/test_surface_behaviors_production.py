"""Other native surface behaviors through real PostgreSQL and isolated publication."""

import pytest

from fea_backend.domain.execution import PublishedResult
from fea_backend.domain.models import CanonicalModel
from fea_backend.solvers.native.shell.adapter import ENGINE, NativeShellAdapter
from fea_backend.solvers.native.shell.verification import (
    SURFACE_POLICY,
    surface_benchmark,
    surface_outputs,
)
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_mitc4_production import http as http
from tests.integration.db.test_mitc4_production import registry as registry
from tests.integration.db.test_native_plans import revision_bytes
from tests.integration.db.test_preprocessing import pipeline as pipeline

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize(
    "behavior,mode",
    [
        ("Membrane", "pure"),
        ("Membrane", "mixed"),
        ("Plate-Thin", "pressure"),
        ("Plate-Thin", "mixed"),
        ("Shell-Thin", "selfweight"),
        ("Shell-Thin", "mixed"),
    ],
)
def test_other_surface_frozen_publication_and_masked_query(
    http, pipeline, admin_engine, monkeypatch, behavior, mode
):
    client, headers, worker, _ = http
    value = surface_benchmark(behavior, mixed=mode == "mixed")
    if mode == "pressure":
        value["loads"] = [
            dict(
                id="p",
                kind="normal_pressure",
                pattern_id="pattern",
                target_id="shell",
                pressure=1.0,
            )
        ]
    if mode == "selfweight":
        value["loads"] = []
        value["gravity"] = [0, 0, -10]
        value["load_patterns"][0]["self_weight_multiplier"] = 1
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(value).model_dump(mode="json")
    )
    before = revision_bytes(admin_engine, revision)
    request = dict(
        analysis=dict(
            kind="linear_static",
            case_ids=["case"],
            output_fields=surface_outputs(behavior),
            wall_time_seconds=60,
            memory_mib=512,
        ),
        solver=dict(mode="auto", allowed_engines=[ENGINE]),
        settings=dict(compiler=SURFACE_POLICY.model_dump(mode="json"), postprocessing={}),
    )

    def prohibit(*args, **kwargs):
        raise AssertionError("HTTP planning executed numerical surface analysis")

    with monkeypatch.context() as guard:
        guard.setattr(NativeShellAdapter, "prepare", prohibit)
        guard.setattr(NativeShellAdapter, "solve", prohibit)
        preview = client.post(
            prefix + "/analysis-plans",
            headers=headers[0],
            json=dict(revision_id=revision, request=request),
        )
    assert preview.status_code == 201, preview.text
    plan = preview.json()["plan"]
    job_body = dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"])
    auth = {**headers[0], "Idempotency-Key": behavior + "-" + mode}
    job = client.post(prefix + "/analysis-jobs", headers=auth, json=job_body)
    assert job.status_code == 202, job.text
    duplicate = client.post(prefix + "/analysis-jobs", headers=auth, json=job_body)
    assert duplicate.json()["job_id"] == job.json()["job_id"]
    result = worker.tick()
    assert isinstance(result, PublishedResult), result
    assert result.quality == "passed" and result.measurements.exit_code == 0
    base = prefix + f"/results/{result.result_id}"
    assert client.get(job.headers["Location"], headers=headers[0]).json()["state"] == "succeeded"
    summary = client.get(base + "/summary", headers=headers[0])
    assert summary.status_code == 200, summary.text
    rows = []
    cursor = None
    for _ in range(12):
        response = client.post(
            base + "/queries",
            headers=headers[0],
            json=dict(field="shell_surface_stress", components=["SXX"], limit=2, cursor=cursor),
        )
        assert response.status_code == 200, response.text
        rows += response.json()["rows"]
        cursor = response.json()["next_cursor"]
        if cursor is None:
            break
    assert cursor is None and len(rows) == (8 if behavior == "Membrane" else 18)
    assert {r["surface_side"] for r in rows} == {"top", "bottom"}
    assert max(r["point_index"] for r in rows) == (3 if behavior == "Membrane" else 8)
    assert {r["formulation"] for r in rows} == {
        {"Membrane": "q4_membrane", "Plate-Thin": "kirchhoff_adini", "Shell-Thin": "q4_adini"}[
            behavior
        ]
    }
    translation = client.post(
        base + "/queries",
        headers=headers[0],
        json=dict(field="nodal_translation", entity_ids=["n1"]),
    )
    row = translation.json()["rows"][0]
    expected_dof = "UX" if behavior == "Membrane" else "UZ"
    if behavior == "Membrane":
        expected = 1 / (1e6 + (2e5 if mode == "mixed" else 0))
    elif mode == "pressure":
        expected = -1 / (8 * (1e7 * 0.1**3 / 12))
    elif mode == "selfweight":
        expected = -100 / (8 * (1e7 * 0.1**3 / 12))
    else:
        expected = -1 / (2 * (1e7 * 0.1**3 / 12 + 200))
    index = row["component_names"].index(expected_dof)
    assert row["components"][index] == pytest.approx(expected, rel=2e-10)
    if mode != "mixed":
        assert row["availability"] == (
            [True, True, False]
            if behavior == "Membrane"
            else ([False, False, True] if behavior == "Plate-Thin" else [True, True, True])
        )
    assert client.get(base + "/summary", headers=headers[2]).status_code == 404
    assert client.get(base + "/summary").status_code == 401
    assert revision_bytes(admin_engine, revision) == before
