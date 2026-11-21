"""Source/TS plan -> actual PG/isolated native child -> formal frozen surface rows."""

import json
from types import SimpleNamespace
from uuid import UUID

import pytest

from fea_backend.domain.execution import PublishedResult
from fea_backend.solvers.registry import production_registry
from tests.integration.db.r05_support import submit
from tests.integration.db.r06_support import review, save_source
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_workers import assert_absent
from tests.r06_cases import KINDS, dimension, document, expected_tip

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.fixture(scope="session")
def registry():
    return production_registry(("native-plane-2d", "native-shell-3d"))


def query_all(client, base, headers, field, **filters):
    rows = []
    cursor = None
    for _ in range(30):
        response = client.post(
            base + "/queries",
            headers=headers,
            json=dict(field=field, limit=2, cursor=cursor, **filters),
        )
        assert response.status_code == 200, response.text
        rows += response.json()["rows"]
        cursor = response.json()["next_cursor"]
        if cursor is None:
            return rows
    raise AssertionError("Bounded result query did not finish")


@pytest.mark.parametrize("kind", KINDS)
def test_r06_frozen_surface_child_fields_masks_and_atomic_publication(
    http, pipeline, registry, tmp_path, kind
):
    client, headers, worker, _ = http
    prefix, frozen = save_source(http, pipeline, kind)
    created = review(http, prefix, frozen, registry, tmp_path)
    assert created.status_code == 201, created.text
    plan = created.json()["plan"]
    submitted, body = submit(http, prefix, plan, "r06-" + kind)
    replay = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "r06-" + kind},
        json=body,
    )
    assert replay.json()["job_id"] == submitted.json()["job_id"]
    result = worker.tick()
    assert isinstance(result, PublishedResult), result
    assert result.quality == "passed" and result.measurements.exit_code == 0
    job = client.get(submitted.headers["Location"], headers=headers[0]).json()
    assert job["state"] == "succeeded" and job["attempt_count"] == 1
    base = prefix + f"/results/{result.result_id}"
    summary = client.get(base + "/summary", headers=headers[0]).json()
    assert summary["revision_id"] == frozen["metadata"]["revision_id"]
    assert summary["plan_id"] == plan["plan_id"] and summary["attempt_id"] == str(result.attempt_id)
    assert summary["provenance"]["plan_hash"] == plan["plan_hash"]
    nodal = query_all(client, base, headers[0], "nodal_translation", entity_ids=["node:2"])[0]
    component, expected = expected_tip(kind)
    actual = nodal["components"][nodal["component_names"].index(component)]
    assert actual == pytest.approx(expected, rel=2e-10, abs=1e-14)
    active = (
        [True, True, False]
        if dimension(kind) == 2 or kind == "membrane"
        else [False, False, True]
        if kind == "plate-thin"
        else [True, True, True]
    )
    assert nodal["availability"] == active
    assert all(
        value is None for value, on in zip(nodal["components"], active, strict=True) if not on
    )
    field = "plane_stress" if dimension(kind) == 2 else "shell_surface_stress"
    samples = query_all(client, base, headers[0], field, components=["SXX"])
    assert len(samples) == (
        4 if dimension(kind) == 2 else 8 if kind in ("membrane", "shell-thick") else 18
    )
    if dimension(kind) == 3:
        assert {r["surface_side"] for r in samples} == {"top", "bottom"}
        assert all(
            r["local_axes"] and r["natural_coordinates"] and r["point_index"] is not None
            for r in samples
        )
    assert (
        client.get(prefix + f"/revisions/{summary['revision_id']}", headers=headers[0]).json()
        == frozen
    )
    assert client.get(base + "/summary", headers=headers[2]).status_code == 404
    from tests.evidence import completion_evidence

    out = completion_evidence("R06")
    (out / f"production-{kind}-{result.job_id}.json").write_text(
        json.dumps(
            dict(
                kind=kind,
                job=job,
                plan_id=plan["plan_id"],
                revision_id=summary["revision_id"],
                engine=plan["solver"],
                quality=result.quality,
                process_exit_code=result.measurements.exit_code,
                component=component,
                unit="m",
                expected=expected,
                actual=actual,
                absolute_error=abs(actual - expected),
                nodal=nodal,
                samples=samples,
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    "scenario",
    [
        "warp",
        "oblique",
        "hanging",
        "thin-general",
        "triangle-bending",
        "membrane-pressure",
        "plate-tangential",
        "mixed-unsupported",
    ],
)
def test_r06_unverified_surface_request_never_publishes_success(
    http, pipeline, registry, tmp_path, admin_engine, scenario
):
    value = document(
        "shell-thin"
        if scenario in ("thin-general", "mixed-unsupported")
        else "membrane"
        if scenario == "membrane-pressure"
        else "plate-thin"
        if scenario == "plate-tangential"
        else "shell-thick"
    )
    model = value["model"]
    if scenario == "warp":
        model["nodes"][2]["z"] = 0.01
    elif scenario == "oblique":
        for node in model["nodes"]:
            node["z"] = node["x"]
    elif scenario == "hanging":
        model["nodes"].append(dict(id=5, x=0.5, y=0, z=0, restraints=[]))
    elif scenario == "thin-general":
        model["nodes"][2]["y"] = 1.3
    elif scenario == "triangle-bending":
        model["shells"][0]["nodes"] = [1, 2, 3]
    elif scenario == "membrane-pressure":
        model["loads"] = [
            dict(
                id=1,
                patternId=1,
                target="shell:1",
                values=[0.001, 0, 0, 0, 0, 0],
                kind="normal_pressure",
                coordinateSystem="local",
            )
        ]
    elif scenario == "plate-tangential":
        model["loads"] = [
            dict(
                id=1,
                patternId=1,
                target="shell:1",
                values=[0.001, 0, 0, 0, 0, 0],
                kind="surface_traction",
                coordinateSystem="local",
            )
        ]
    else:
        model["shellSections"][0]["behavior"] = "Membrane"
        model["shellSections"].append(
            {**model["shellSections"][0], "id": 2, "name": "plate", "behavior": "Plate-Thin"}
        )
        model["shells"].append(dict(id=2, nodes=[1, 2, 3, 4], sectionId="2"))
    client, headers, worker, _ = http
    prefix, frozen = save_source(http, pipeline, "shell-thick", value=value)
    created = review(http, prefix, frozen, registry, tmp_path)
    if created.status_code == 422:
        assert created.json()["code"] and created.json()["issues"]
        assert client.get(prefix + "/analysis-jobs", headers=headers[0]).json()["items"] == []
        return
    assert created.status_code == 201, created.text
    submitted, _ = submit(http, prefix, created.json()["plan"], "r06-negative-" + scenario)
    worker.tick()
    job = client.get(submitted.headers["Location"], headers=headers[0]).json()
    assert job["state"] == "failed" and job["error_code"]
    assert (
        client.get(submitted.headers["Location"] + "/result", headers=headers[0]).status_code == 404
    )
    assert_absent(admin_engine, SimpleNamespace(job_id=UUID(job["job_id"])))
