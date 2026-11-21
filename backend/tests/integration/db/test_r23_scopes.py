"""Four projects/two tenants: actual native jobs, indexed results, exports and RLS."""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update

from fea_backend.domain.execution import PublishedResult
from fea_backend.infrastructure.db.mappings import JobRow, MembershipRow, ResultSetRow
from fea_backend.infrastructure.db.uow import PostgresUnitOfWork
from tests.evidence import completion_evidence
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_http_jobs import plan_and_submit, save
from tests.integration.db.test_http_jobs import registry as registry
from tests.integration.db.test_r21_exports import configure

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.fixture
def scopes(scopes):
    a, a2, b = scopes
    return a, a2, b, b.model_copy(update={"project_id": uuid4()})


def test_two_tenants_four_projects_native_indexed_export_and_revoked_cache(
    http, jobs, pipeline, cantilever, app_engine, admin_engine
):
    client, headers, worker, app = http
    records = []
    for index, scope in enumerate(pipeline[3]):
        selected = client, [headers[index]], worker, app
        selected_pipeline = (*pipeline[:3], (scope,), pipeline[4])
        prefix, revision = save(selected, selected_pipeline, cantilever)
        submitted, _ = plan_and_submit(selected, prefix, revision, "r23-shared-key")
        assert submitted.status_code == 202
        records.append(dict(prefix=prefix, revision=revision, job=submitted.json()["job_id"]))
    assert len({item["job"] for item in records}) == 4

    # Concurrent replay uses each job's actual frozen plan, retaining its reservation.
    def exact_replay(index):
        item = records[index]
        response = client.get(
            item["prefix"] + "/analysis-jobs/" + item["job"], headers=headers[index]
        )
        job = response.json()
        plan = client.get(
            item["prefix"] + "/analysis-plans/" + job["plan_id"], headers=headers[index]
        )
        assert plan.status_code == 200, plan.text
        frozen = plan.json()["plan"]
        duplicate = client.post(
            item["prefix"] + "/analysis-jobs",
            headers={**headers[index], "Idempotency-Key": "r23-shared-key"},
            json={"plan_id": frozen["plan_id"], "expected_plan_hash": frozen["plan_hash"]},
        )
        assert duplicate.status_code == 202 and duplicate.json()["job_id"] == item["job"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(exact_replay, range(4)))
    results = []
    for _ in range(4):
        result = worker.tick()
        assert isinstance(result, PublishedResult), result
        results.append(result)
    by_job = {str(result.job_id): result for result in results}
    checks = []
    configure(http, jobs)
    for index, item in enumerate(records):
        result = by_job[item["job"]]
        base = item["prefix"] + f"/results/{result.result_id}"
        item["result"] = str(result.result_id)
        endpoints = [
            ("GET", "/revisions/" + item["revision"], None),
            ("GET", "/analysis-jobs/" + item["job"], None),
            ("GET", "/analysis-jobs/" + item["job"] + "/events", None),
            ("GET", f"/results/{result.result_id}/manifest", None),
            ("GET", f"/results/{result.result_id}/chunks", None),
            ("GET", f"/results/{result.result_id}/chunks/0", None),
            ("POST", f"/results/{result.result_id}/queries", {"field": "nodal_translation"}),
            ("GET", f"/artifacts/{result.manifest_artifact.artifact_id}/download", None),
        ]
        for target, scope in enumerate(pipeline[3]):
            for method, suffix, body in endpoints:
                response = client.request(
                    method, records[target]["prefix"] + suffix, headers=headers[target], json=body
                )
                expected = 200 if target == index else 404
                assert response.status_code == expected, (index, target, suffix, response.text)
                if expected == 404:
                    assert response.json()["trace_id"] == response.headers["X-Request-ID"]
                    assert all(h["Authorization"][7:] not in response.text for h in headers)
                    assert str(app.state.settings.data_dir) not in response.text
            identity = app.state.identity_provider.authenticate(
                headers[target]["Authorization"][7:]
            )
            _, authorized = app.state.authorization.require(
                identity, scope.project_id, "results:read"
            )
            with PostgresUnitOfWork(app_engine, authorized) as uow:
                found = uow._active().scalar(
                    select(ResultSetRow.id).where(ResultSetRow.id == result.result_id)
                )
                assert (found is not None) == (target == index)
        for target in range(4):
            if pipeline[3][target].tenant_id != pipeline[3][index].tenant_id:
                denied = client.get(base + "/chunks", headers=headers[target])
                assert denied.status_code == 404
        response = client.post(
            base + "/exports",
            headers={**headers[index], "Idempotency-Key": "r23-export"},
            json={"format": "json", "query": {"field": "nodal_translation"}},
        )
        assert response.status_code == 202, response.text
        item["export"] = response.json()["job"]["job_id"]
        checks.append(
            dict(project=index, result=str(result.result_id), scoped_paths=len(endpoints))
        )
    for _ in range(4):
        outcome = worker.tick()
        assert outcome.state == "succeeded", outcome
    for index, item in enumerate(records):
        path = item["prefix"] + "/export-jobs/" + item["export"]
        status = client.get(path, headers=headers[index])
        assert status.status_code == 200, status.text
        artifact = status.json()["output"]["artifact"]
        suffix = f"/artifacts/{artifact['artifact_id']}/download"
        data = client.get(item["prefix"] + suffix, headers=headers[index])
        assert data.status_code == 200
        assert artifact["checksum"] == "sha256:" + hashlib.sha256(data.content).hexdigest()
        for target in range(4):
            if target != index:
                assert (
                    client.get(
                        records[target]["prefix"] + suffix, headers=headers[target]
                    ).status_code
                    == 404
                )
                assert (
                    client.get(
                        path.replace(item["prefix"], records[target]["prefix"]),
                        headers=headers[target],
                    ).status_code
                    == 404
                )
    # Warm indexed reads above, then revoke the actual second-tenant membership.
    revoked = pipeline[3][2]
    with admin_engine.begin() as connection:
        connection.execute(
            update(MembershipRow)
            .where(
                MembershipRow.tenant_id == revoked.tenant_id,
                MembershipRow.user_id == revoked.principal_id,
            )
            .values(active=False)
        )
    for index in (2, 3):
        item = records[index]
        for suffix in (
            f"/results/{item['result']}/chunks",
            "/analysis-jobs/" + item["job"] + "/events",
            "/export-jobs/" + item["export"],
        ):
            denied = client.get(item["prefix"] + suffix, headers=headers[index])
            assert denied.status_code in (401, 404), denied.text
    for index in (0, 1):
        assert (
            client.get(
                records[index]["prefix"] + f"/results/{records[index]['result']}/chunks",
                headers=headers[index],
            ).status_code
            == 200
        )
    with admin_engine.connect() as connection:
        reservations = (
            connection.execute(
                select(JobRow.reserved_ms).where(
                    JobRow.id.in_(
                        [UUID(item[key]) for item in records for key in ("job", "export")]
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(reservations) == 8 and set(reservations) == {0}
    (completion_evidence("R23") / "scope-matrix.json").write_text(
        json.dumps(
            dict(
                status="passed",
                tenants=2,
                projects=4,
                native_jobs=4,
                export_jobs=4,
                concurrent_duplicate_requests=4,
                resource_paths=8,
                checks=checks,
                warmed_indexed_reads_reauthorized=True,
                revoked_tenant_does_not_affect_other=True,
                remaining_reserved_ms=sum(reservations),
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
