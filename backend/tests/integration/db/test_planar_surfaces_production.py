"""CST/general-Q4 via real PostgreSQL, frozen HTTP plans and isolated publication."""

import numpy as np
import pytest

from fea_backend.domain.execution import PublishedResult
from fea_backend.domain.models import CanonicalModel
from fea_backend.solvers.native.shell.adapter import ENGINE, NativeShellAdapter
from fea_backend.solvers.native.shell.verification import (
    PLANAR_POLICY,
    planar_benchmark,
    surface_outputs,
)
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_mitc4_production import http as http
from tests.integration.db.test_mitc4_production import registry as registry
from tests.integration.db.test_native_plans import revision_bytes
from tests.integration.db.test_preprocessing import pipeline as pipeline

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]
CASES = [
    ("triangle-membrane", "pure"),
    ("triangle-membrane", "mixed"),
    ("triangle-membrane", "selfweight"),
    ("quad-membrane", "pure"),
    ("quad-shell", "pure"),
    ("quad-shell", "mixed"),
    ("quad-shell", "pressure"),
    ("quad-shell", "selfweight"),
]


@pytest.mark.parametrize("kind,mode", CASES)
def test_planar_surface_real_publication_query_and_resultants(
    http, pipeline, admin_engine, monkeypatch, kind, mode
):
    client, headers, worker, _ = http
    value = planar_benchmark(kind, mixed=mode == "mixed")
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
        value["gravity"] = [0, 0, -10] if kind == "quad-shell" else [10, 0, 0]
        value["load_patterns"][0]["self_weight_multiplier"] = 1
    behavior = "Shell-Thick" if kind == "quad-shell" else "Membrane"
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
        settings=dict(compiler=PLANAR_POLICY.model_dump(mode="json"), postprocessing={}),
    )

    def prohibit(*args, **kwargs):
        raise AssertionError("HTTP planning executed a numerical surface solve")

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
    body = dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"])
    auth = {**headers[0], "Idempotency-Key": kind + "-" + mode}
    job = client.post(prefix + "/analysis-jobs", headers=auth, json=body)
    assert job.status_code == 202, job.text
    duplicate = client.post(prefix + "/analysis-jobs", headers=auth, json=body)
    assert duplicate.json()["job_id"] == job.json()["job_id"]
    result = worker.tick()
    assert isinstance(result, PublishedResult), result
    assert result.quality == "passed" and result.measurements.exit_code == 0
    assert client.get(job.headers["Location"], headers=headers[0]).json()["state"] == "succeeded"
    base = prefix + f"/results/{result.result_id}"
    assert client.get(base + "/summary", headers=headers[0]).status_code == 200
    stress = []
    cursor = None
    for _ in range(8):
        response = client.post(
            base + "/queries",
            headers=headers[0],
            json=dict(field="shell_surface_stress", components=["SXX"], limit=2, cursor=cursor),
        )
        assert response.status_code == 200, response.text
        stress += response.json()["rows"]
        cursor = response.json()["next_cursor"]
        if cursor is None:
            break
    assert cursor is None and len(stress) == (4 if kind == "triangle-membrane" else 8)
    assert {r["topology"] for r in stress} == (
        {"shell3"} if kind == "triangle-membrane" else {"shell4"}
    )
    assert {r["formulation"] for r in stress} == {
        {
            "triangle-membrane": "cst_membrane",
            "quad-membrane": "q4_membrane",
            "quad-shell": "mindlin_mitc4",
        }[kind]
    }
    assert {r["surface_side"] for r in stress} == {"top", "bottom"}
    if mode in {"pure", "mixed"}:
        query = client.post(
            base + "/queries",
            headers=headers[0],
            json=dict(
                field="nodal_translation",
                entity_ids=["n1"],
                components=["UZ" if kind == "quad-shell" else "UX"],
            ),
        )
        assert query.status_code == 200, query.text
        expected = -0.0005 if kind == "quad-shell" else 1 / (1e6 + (2e5 if mode == "mixed" else 0))
        assert query.json()["rows"][0]["components"][0] == pytest.approx(expected, rel=2e-10)
    else:
        f = client.post(
            base + "/queries", headers=headers[0], json=dict(field="support_force")
        ).json()["rows"]
        m = client.post(
            base + "/queries", headers=headers[0], json=dict(field="support_moment")
        ).json()["rows"]
        force = sum((np.array([v or 0 for v in row["components"]]) for row in f), np.zeros(3))
        moment = sum((np.array([v or 0 for v in row["components"]]) for row in m), np.zeros(3))
        moment += sum(
            (np.cross(row["coordinates"], [v or 0 for v in row["components"]]) for row in f),
            np.zeros(3),
        )
        if kind == "triangle-membrane":
            expected_force, expected_moment = [-100, 0, 0], [0, 0, 50]
        else:
            q = 1 if mode == "pressure" else 100
            expected_force, expected_moment = [0, 0, 1.15 * q], [0.665 * q, -0.6 * q, 0]
        np.testing.assert_allclose(force, expected_force, atol=1e-7)
        np.testing.assert_allclose(moment, expected_moment, atol=1e-7)
    assert client.get(base + "/summary", headers=headers[2]).status_code == 404
    assert client.get(base + "/summary").status_code == 401
    assert revision_bytes(admin_engine, revision) == before
