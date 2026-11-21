import json

import pytest
from sqlalchemy import select

from fea_backend.domain.execution import PublishedResult
from fea_backend.infrastructure.db.mappings import JobRow, ResultSetRow
from tests.integration.db.r05_support import review, save_source, submit
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_http_jobs import registry as registry
from tests.r05_cases import IZ, E, L, tip

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize("dimension,roll", [(2, 0), (3, 37)])
def test_r05_frontend_multicase_frozen_child_formal_results(
    http, pipeline, admin_engine, dimension, roll
):
    client, headers, worker, _ = http
    prefix, frozen = save_source(http, pipeline, dimension, roll=roll)
    created = review(http, prefix, frozen, dimension, baseline=0.002)
    assert created.status_code == 201, created.text
    plan = created.json()["plan"]
    submitted, body = submit(http, prefix, plan, f"r05-production-{dimension}")
    replay = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": f"r05-production-{dimension}"},
        json=body,
    )
    assert replay.status_code == 202 and replay.json()["job_id"] == submitted.json()["job_id"]
    result = worker.tick()
    assert isinstance(result, PublishedResult), result
    assert result.measurements.exit_code == 0 and result.quality == "passed"
    job = client.get(submitted.headers["Location"], headers=headers[0]).json()
    assert job["state"] == "succeeded" and job["attempt_count"] == 1
    base = prefix + f"/results/{result.result_id}"
    summary = client.get(base + "/summary", headers=headers[0]).json()
    assert summary["revision_id"] == frozen["metadata"]["revision_id"]
    assert summary["plan_id"] == plan["plan_id"] and summary["attempt_id"] == str(result.attempt_id)
    assert summary["provenance"]["plan_hash"] == plan["plan_hash"]
    assert summary["provenance"]["revision_hash"] == frozen["metadata"]["content_hash"]
    receipt = []
    for field in ("nodal_translation", "nodal_rotation"):
        response = client.post(
            base + "/queries",
            headers=headers[0],
            json=dict(field=field, entity_ids=["node:2"], limit=100),
        )
        assert response.status_code == 200, response.text
        for row in response.json()["rows"]:
            expected = tip(dimension, row["case_id"], roll=roll, baseline=0.002)
            part = expected[:3] if field == "nodal_translation" else expected[3:]
            active = (
                ((0, 1) if field == "nodal_translation" else (2,)) if dimension == 2 else (0, 1, 2)
            )
            for i in range(3):
                if i not in active:
                    assert row["components"][i] is None and row["availability"][i] is False
                    continue
                actual = row["components"][i]
                assert actual == pytest.approx(part[i], rel=2e-10, abs=1e-13)
                receipt.append(
                    dict(
                        field=field,
                        case=row["case_id"],
                        component=row["component_names"][i],
                        unit=row["unit"],
                        expected=part[i],
                        actual=actual,
                        absolute_error=abs(actual - part[i]),
                    )
                )
    assert len(receipt) == (18 if dimension == 2 else 54)
    assert (
        client.get(prefix + f"/revisions/{summary['revision_id']}", headers=headers[0]).json()
        == frozen
    )
    with admin_engine.connect() as conn:
        assert len(list(conn.scalars(select(JobRow.id).where(JobRow.id == result.job_id)))) == 1
        assert (
            len(
                list(
                    conn.scalars(
                        select(ResultSetRow.id).where(ResultSetRow.job_id == result.job_id)
                    )
                )
            )
            == 1
        )
    from tests.evidence import completion_evidence

    out = completion_evidence("R05")
    (out / f"production-{dimension}d-{result.job_id}.json").write_text(
        json.dumps(
            dict(
                job_id=str(result.job_id),
                revision_id=str(result.revision_id),
                plan_id=str(result.plan_id),
                attempt_id=str(result.attempt_id),
                engine=plan["solver"],
                quality=result.quality,
                process_exit_code=result.measurements.exit_code,
                measurements=receipt,
                unchanged_revision=True,
                idempotent_single_job_result=True,
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize("dimension", [2, 3])
def test_r05_frontend_releases_real_child_and_internal_quartic_field(http, pipeline, dimension):
    client, headers, worker, _ = http
    prefix, frozen = save_source(http, pipeline, dimension, scenario="release")
    created = review(http, prefix, frozen, dimension)
    assert created.status_code == 201, created.text
    submitted, _ = submit(http, prefix, created.json()["plan"], f"r05-release-{dimension}")
    result = worker.tick()
    assert isinstance(result, PublishedResult), result
    rows, cursor = [], None
    for _ in range(20):
        response = client.post(
            prefix + f"/results/{result.result_id}/queries",
            headers=headers[0],
            json=dict(
                field="member_displacement",
                entity_ids=["frame:1"],
                components=["dy"],
                limit=100,
                cursor=cursor,
            ),
        )
        assert response.status_code == 200, response.text
        rows.extend(response.json()["rows"])
        cursor = response.json()["next_cursor"]
        if not cursor:
            break
    assert cursor is None
    mid = [row for row in rows if abs(row["station"] - L / 2) < 1e-12]
    assert mid, [(row["station"], row["component_names"]) for row in rows]
    assert mid[0]["coordinate_system"] == "local" and mid[0]["unit"] == "m"
    actual = mid[0]["components"][0]
    assert actual == pytest.approx(-5 * 500 * L**4 / (384 * E * IZ), rel=2e-10, abs=1e-13)
    assert (
        client.get(submitted.headers["Location"], headers=headers[0]).json()["state"] == "succeeded"
    )
