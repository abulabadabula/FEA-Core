"""Disposable PG/HTTP -> actual Worker and OS child -> indexed direct response or failed trace."""

import math
from threading import Event
from uuid import UUID, uuid4

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError

from fea_backend.api.app import create_app
from fea_backend.config import Settings
from fea_backend.domain.security import ACTIONS
from fea_backend.domain.models import CanonicalModel
from fea_backend.infrastructure.backup.references import inventory
from fea_backend.infrastructure.backup.common import HEAD
from fea_backend.infrastructure.db.direct_history import PostgresDirectPublisher
from fea_backend.infrastructure.db.mappings import ArtifactRow, AttemptRow, JobRow
from fea_backend.infrastructure.db.results import PostgresResultPublisher
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner.direct_history_task import DirectRunner
from fea_backend.workers.runner.worker import Worker
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_native_plans import credential
from tests.integration.db.test_preprocessing import pipeline as pipeline
from tests.integration.db.test_http_jobs import save

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.fixture(scope="session")
def registry():
    return production_registry(("native-connected-3d",))


@pytest.fixture
def direct_http(jobs, pipeline, app_url, admin_engine, tmp_path, direct_store):
    headers = []
    for scope in pipeline[3]:
        credential_id, header = credential(admin_engine, scope)
        # The existing helper intentionally starts with a small token scope.
        from fea_backend.infrastructure.db.mappings import CredentialRow
        with admin_engine.begin() as conn:
            conn.execute(update(CredentialRow).where(CredentialRow.id == credential_id).values(scopes=sorted(ACTIONS)))
        headers.append(header)
    app = create_app(Settings(database_url=app_url, solver_allowlist=("native-connected-3d",),
        queue_policy=jobs[0].policy, data_dir=direct_store))
    stop = Event()
    runner = DirectRunner(jobs[1], app.state.jobs, app.state.artifacts, PostgresDirectPublisher(jobs[1]),
        tmp_path / "work", stop)
    worker = Worker(jobs[1], app.state.jobs, app.state.artifacts, PostgresResultPublisher(jobs[1]),
        tmp_path / "work", heartbeat_seconds=0.1, direct_runner=runner, shutdown=stop)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        yield client, headers, worker, app


@pytest.fixture(scope="session")
def direct_store(tmp_path_factory):
    return tmp_path_factory.mktemp("r20-direct-store")


def definition(fail=False):
    return dict(material_policy="fixed_geometry_bilinear_hinge_dynamics",
        initial_state="zero_displacement_zero_velocity_unstrained", line_search="armijo_20_halvings_fixed_time_step",
        hinge_sources=[dict(hinge_id="hinge", stiffness_basis="independent series spring benchmark",
            yield_basis="elastic-limit benchmark", hardening_basis="explicit benchmark")], settings=dict(
            id="direct", constitutive=dict(hinges=[dict(id="hinge", element_id="member:1", end="I", axis="RZ",
                stiffness_nm_rad=1e7, yield_moment_nm=1e30, hardening_ratio=0.02)]),
            mass=dict(nodal=[dict(node_id="node:j", mass_kg=1000)]),
            grid=dict(dt=0.01, steps=80, output_stride=3, excitations=[dict(direction="UY", scale_m_s2=2.0,
                extrapolation="reject", function=dict(id="a", kind="time_history", damping=0.0,
                    points=[[0.0, 1.0], [1.0, 1.0]]))]), newton=dict(max_iterations=2 if fail else 30)))


@pytest.mark.parametrize("finish", ["publish", "fail", "cancel"])
def test_actual_direct_job_publication_failure_or_cancellation(direct_http, pipeline, admin_engine, finish):
    client, headers, worker, app = direct_http
    prefix, revision_id = save(direct_http, pipeline, CanonicalModel.model_validate(benchmark_model()).model_dump(mode="json"))
    revision = UUID(revision_id)
    project = pipeline[3][0].project_id
    request = dict(analysis=dict(kind="linear_static", case_ids=["case:1"],
        output_fields=["nodal_translation", "support_force", "member_force"], wall_time_seconds=60, memory_mib=512),
        settings=dict(compiler=dict(constraint_policy="spatial_rigid_3d")))
    response = client.post(prefix + "/analysis-plans", headers=headers[0], json=dict(revision_id=str(revision), request=request))
    assert response.status_code == 201, response.text
    plan = response.json()["plan"]
    url = prefix + f"/analysis-plans/{plan['plan_id']}"
    response = client.post(url + "/direct-history-review", headers=headers[0],
        json=dict(definition=definition(finish == "fail"), wall_time_seconds=60, memory_mib=512))
    assert response.status_code == 200, response.text
    review = response.json()
    assert review["task"] is not None and not review["issues"], review
    body = dict(task=review["task"], expected_review_hash=review["review_hash"])
    auth = {**headers[0], "Idempotency-Key": "r20-direct-" + uuid4().hex}
    response = client.post(url + "/direct-history-jobs", headers=auth, json=body)
    assert response.status_code == 202, response.text
    job_id = UUID(response.json()["job"]["job_id"])
    assert client.post(url + "/direct-history-jobs", headers=auth, json=body).json()["job"]["job_id"] == str(job_id)
    endpoint = prefix + f"/direct-history-jobs/{job_id}"
    assert client.get(endpoint, headers=headers[2]).status_code == 404
    if finish == "cancel":
        response = client.post(prefix + f"/analysis-jobs/{job_id}/cancel", headers=headers[0])
        assert response.status_code == 200, response.text
        assert worker.tick() is None
    else:
        result = worker.tick()
        assert result is not None and result.job_id == job_id
    response = client.get(endpoint, headers=headers[0])
    assert response.status_code == 200, response.text
    status = response.json()
    with admin_engine.connect() as conn:
        assert conn.scalar(text("SELECT version_num FROM fea.alembic_version")) == HEAD
        assert conn.scalar(select(JobRow.state).where(JobRow.id == job_id)) == status["job"]["state"]
        published = list(conn.scalars(select(ArtifactRow.id).where(ArtifactRow.job_id == job_id, ArtifactRow.state == "published")))
        attempts = list(conn.scalars(select(AttemptRow).where(AttemptRow.job_id == job_id)))
        assert inventory(conn, app.state.artifacts.store.store_id, code="BACKUP_INVALID").jobs >= 1
    assert status["job"]["reserved_ms"] == 0
    if finish != "publish":
        assert status.get("output") is None and not published
        if finish == "cancel":
            assert status["job"]["state"] == "cancelled" and not attempts
            assert status.get("diagnostic") is None
        else:
            assert status["job"]["state"] == "failed", status
            assert status["job"]["error_code"] == "NONLINEAR_NONCONVERGENCE", status
            diagnostic = status["diagnostic"]
            assert diagnostic["report"]["diagnostic"]["failed_step"] == 1
            assert diagnostic["report"]["diagnostic"]["last_committed_step"] == 0
            assert len(diagnostic["report"]["diagnostic"]["iterations"]) == 2
            assert len(attempts) == 1
            with pytest.raises(DBAPIError), admin_engine.begin() as conn:
                conn.execute(update(JobRow).where(JobRow.id == job_id).values(task_diagnostic=None))
        return
    assert status["job"]["state"] == "succeeded", status
    assert status.get("diagnostic") is None and len(published) == 1 and len(attempts) == 1
    assert status["output"]["measurements"]["isolation"] == "windows-job-object/1"
    assert status["output"]["measurements"]["pid"] > 0
    response = client.get(endpoint + "/metadata", headers=headers[0])
    assert response.status_code == 200, response.text
    metadata = response.json()
    assert metadata["source"]["revision_id"] == str(revision)
    assert metadata["sample_count"] == 28 and metadata["geometry"]["basis"] == "frozen_compiled_nodal_chords"
    compliance = 3.0**3 / (3 * 200e9 * 8e-6) + 3.0**2 / 1e7
    omega = math.sqrt(1 / (1000 * compliance))
    phase = 2 * math.atan(omega * 0.01 / 2)
    expected = -2 / omega**2 * (1 - np.cos(np.arange(81) * phase))
    offset, rows = 0, []
    while offset is not None:
        response = client.post(endpoint + "/channel", headers=headers[0], json=dict(node_id="node:j", dof="UY",
            field="displacements", offset=offset, limit=17))
        assert response.status_code == 200, response.text
        page = response.json(); rows.extend(page["rows"]); offset = page["next_offset"]
    assert len(rows) == 28 and rows[-1]["step"] == 80
    assert [row["value"] for row in rows] == pytest.approx([expected[row["step"]] for row in rows], rel=1e-10, abs=1e-13)
    response = client.post(endpoint + "/peak", headers=headers[0], json=dict(node_id="node:j", dof="UY", field="displacements"))
    assert response.status_code == 200, response.text
    peak = response.json()
    assert peak["minimum"] == pytest.approx(float(expected.min()), rel=1e-10)
    assert peak["minimum_step"] == int(expected.argmin()) and peak["minimum_step"] not in {r["step"] for r in rows}
    node = next(i for i, n in enumerate(metadata["geometry"]["nodes"]) if n["source_id"] == "node:j")
    for start in (0, 16, 27):
        response = client.post(endpoint + "/motion", headers=headers[0], json=dict(offset=start, limit=4))
        assert response.status_code == 200, response.text
        for frame in response.json()["frames"]:
            assert frame["translations"][node][1] == pytest.approx(float(expected[frame["step"]]), rel=1e-10, abs=1e-13)
    response = client.post(endpoint + "/hinges", headers=headers[0], json=dict(sample_index=27))
    assert response.status_code == 200 and response.json()["rows"][0]["id"] == "hinge", response.text
    assert client.get(endpoint + "/metadata", headers=headers[2]).status_code == 404


@pytest.mark.parametrize("kind", ["pdelta", "axial"])
def test_repaired_original_task_guards_allow_reviewed_cases_only(direct_http, pipeline, admin_engine, kind):
    client, headers, _, _ = direct_http
    document = benchmark_model()
    document["supports"].append(dict(node_id="node:j", fixed_dofs=["UY", "UZ", "RX", "RY", "RZ"]))
    prefix, revision = save(direct_http, pipeline, CanonicalModel.model_validate(document).model_dump(mode="json"))
    response = client.post(prefix + "/analysis-plans", headers=headers[0], json=dict(revision_id=revision,
        request=dict(analysis=dict(kind="linear_static", case_ids=["case:1"],
            output_fields=["nodal_translation", "support_force", "member_force"], wall_time_seconds=60, memory_mib=512),
            settings=dict(compiler=dict(constraint_policy="spatial_rigid_3d")))))
    assert response.status_code == 201, response.text
    plan = response.json()["plan"]
    url = prefix + f"/analysis-plans/{plan['plan_id']}"
    if kind == "pdelta":
        route = "pdelta"
        settings = dict(case_ids=["case:1"], formulation="iterated_initial_force_eb/1")
    else:
        route = "axial"
        settings = dict(id="axial", idealization="axial_only_from_eb_geometry/1",
            assignments=[dict(element_id="member:1", behavior="bilateral")], case_ids=["case:1"],
            member_load_policy="reject_member_loads_and_active_self_weight", mass_policy="not_used_in_static_axial_analysis",
            geometric_policy="fixed_geometry_no_pdelta")
    request = dict(settings=settings, wall_time_seconds=60, memory_mib=512)
    response = client.post(url + f"/{route}-review", headers=headers[0], json=request)
    assert response.status_code == 200, response.text
    review = response.json()
    assert review["task"] is not None and not review["issues"], review
    invalid = {**request, "settings": {**settings, "case_ids": ["case:not-reviewed"]}}
    refused = client.post(url + f"/{route}-review", headers=headers[0], json=invalid)
    assert refused.status_code == 200 and refused.json()["task"] is None, refused.text
    response = client.post(url + f"/{route}-jobs", headers={**headers[0], "Idempotency-Key": "r20-guard-" + uuid4().hex},
        json=dict(task=review["task"], expected_review_hash=review["review_hash"]))
    assert response.status_code == 202, response.text
    job_id = UUID(response.json()["job"]["job_id"])
    response = client.post(prefix + f"/analysis-jobs/{job_id}/cancel", headers=headers[0])
    assert response.status_code == 200, response.text
    with admin_engine.connect() as conn:
        assert conn.scalar(select(JobRow.state).where(JobRow.id == job_id)) == "cancelled"



def test_actual_pdelta_failure_trace(direct_http, pipeline, admin_engine, tmp_path):
    from fea_backend.infrastructure.db.pdelta import PostgresPDeltaPublisher
    from fea_backend.workers.runner.pdelta_task import PDeltaRunner
    from tests.numerical.native3d.test_advanced3d import column
    client, headers, worker, app = direct_http
    worker.pdelta_runner = PDeltaRunner(worker.queue, app.state.jobs, app.state.artifacts,
        PostgresPDeltaPublisher(worker.queue), tmp_path / "pdelta-work", worker.shutdown)
    prefix, revision_id = save(direct_http, pipeline, CanonicalModel.model_validate(column(2, 15000)).model_dump(mode="json"))
    request = dict(analysis=dict(kind="linear_static", case_ids=["case:1"],
        output_fields=["nodal_translation", "support_force", "member_force"], wall_time_seconds=60, memory_mib=512),
        settings=dict(compiler=dict(constraint_policy="spatial_rigid_3d")))
    response = client.post(prefix + "/analysis-plans", headers=headers[0], json=dict(revision_id=revision_id, request=request))
    assert response.status_code == 201, response.text
    url = prefix + f"/analysis-plans/{response.json()['plan']['plan_id']}"
    response = client.post(url + "/pdelta-review", headers=headers[0], json=dict(
        settings=dict(case_ids=["case:1"], load_steps=1, max_iterations=2), wall_time_seconds=60, memory_mib=512))
    assert response.status_code == 200, response.text
    review = response.json()
    assert review["task"] is not None and not review["issues"], review
    body = dict(task=review["task"], expected_review_hash=review["review_hash"])
    auth = {**headers[0], "Idempotency-Key": "r16-diagnostic-" + uuid4().hex}
    response = client.post(url + "/pdelta-jobs", headers=auth, json=body)
    assert response.status_code == 202, response.text
    job_id = UUID(response.json()["job"]["job_id"])
    endpoint = prefix + f"/pdelta-jobs/{job_id}"
    result = worker.tick()
    assert result is not None and result.job_id == job_id
    response = client.get(endpoint, headers=headers[0])
    assert response.status_code == 200, response.text
    status = response.json()
    assert status["job"]["state"] == "failed", status
    assert status["job"]["error_code"] == "PDELTA_NONCONVERGENCE"
    assert status.get("output") is None and status["job"]["reserved_ms"] == 0
    diagnostic = status["diagnostic"]; trace = diagnostic["report"]["diagnostic"]
    assert trace["case_id"] == "case:1" and trace["failed_step"] == 1 and trace["last_converged_step"] == 0
    assert len(trace["iterations"]) == 2 and trace["iterations"][-1]["displacement_change"] > 1e-8
    assert diagnostic["report"]["revision_id"] == revision_id
    assert client.get(endpoint, headers=headers[2]).status_code == 404
    retry = client.post(url + "/pdelta-jobs", headers=auth, json=body)
    assert retry.status_code == 202 and retry.json()["diagnostic"] == diagnostic
    with admin_engine.connect() as conn:
        assert not list(conn.scalars(select(ArtifactRow.id).where(ArtifactRow.job_id == job_id, ArtifactRow.state == "published")))
        assert conn.scalar(select(AttemptRow.id).where(AttemptRow.job_id == job_id)) == UUID(diagnostic["attempt_id"])
        assert inventory(conn, app.state.artifacts.store.store_id, code="BACKUP_INVALID").jobs >= 1
    with pytest.raises(DBAPIError), admin_engine.begin() as conn:
        conn.execute(update(JobRow).where(JobRow.id == job_id).values(task_diagnostic=None))



def test_actual_pdelta_indexed_publication(direct_http, pipeline, admin_engine, tmp_path, monkeypatch):
    from fea_backend.infrastructure.db.pdelta import PostgresPDeltaPublisher
    from fea_backend.workers.runner.pdelta_task import PDeltaRunner
    from fea_backend.application.result_queries.pdelta import PDeltaService
    from tests.numerical.native3d.test_advanced3d import column
    client, headers, worker, app = direct_http
    worker.pdelta_runner = PDeltaRunner(worker.queue, app.state.jobs, app.state.artifacts,
        PostgresPDeltaPublisher(worker.queue), tmp_path / "pdelta-index", worker.shutdown)
    document = column(12, 15000)
    document["elements"][0]["end_geometry"] = dict(rigid_length_i=0.1)
    document["elements"][-1]["end_geometry"] = dict(rigid_length_j=0.05)
    document["load_combinations"] = [dict(id="combination:1", kind="linear_add", cases=[dict(case_id="case:1", factor=2.0)])]
    prefix, revision_id = save(direct_http, pipeline, CanonicalModel.model_validate(document).model_dump(mode="json"))
    cases = ["case:1", "combination:1"]
    request = dict(analysis=dict(kind="linear_static", case_ids=cases,
        output_fields=["nodal_translation", "support_force", "member_force"], wall_time_seconds=60, memory_mib=512),
        settings=dict(compiler=dict(constraint_policy="spatial_rigid_3d")))
    response = client.post(prefix + "/analysis-plans", headers=headers[0], json=dict(revision_id=revision_id, request=request))
    assert response.status_code == 201, response.text
    url = prefix + f"/analysis-plans/{response.json()['plan']['plan_id']}"
    response = client.post(url + "/pdelta-review", headers=headers[0], json=dict(
        settings=dict(case_ids=cases), wall_time_seconds=60, memory_mib=512))
    assert response.status_code == 200, response.text
    review = response.json()
    assert review["task"] is not None and not review["issues"], review
    response = client.post(url + "/pdelta-jobs", headers={**headers[0], "Idempotency-Key": "r16-index-" + uuid4().hex},
        json=dict(task=review["task"], expected_review_hash=review["review_hash"]))
    assert response.status_code == 202, response.text
    job_id = UUID(response.json()["job"]["job_id"])
    assert worker.tick().job_id == job_id
    endpoint = prefix + f"/pdelta-jobs/{job_id}"
    status = client.get(endpoint, headers=headers[0]).json()
    assert status["job"]["state"] == "succeeded", status
    output = status["output"]; index = output["index"]
    assert index["artifact_checksum"] == output["receipt_hash"] == output["artifact"]["checksum"]
    assert output["measurements"]["isolation"] == "windows-job-object/1"
    def no_full_receipt(*args):
        raise AssertionError("Indexed endpoint attempted full receipt read")
    monkeypatch.setattr(PDeltaService, "receipt", no_full_receipt)
    for number, case in enumerate(index["cases"], 1):
        assert case["responses"] > 200
        offset, rows = 0, []
        while offset is not None:
            response = client.post(endpoint + "/responses", headers=headers[0], json=dict(case_id=case["case_id"], offset=offset, limit=137))
            assert response.status_code == 200, response.text
            page = response.json(); rows.extend(page["rows"]); offset = page["next_offset"]
        assert [r["index"] for r in rows] == list(range(case["responses"]))
        tip = next(r for r in rows if r["channel"]["entity_id"] == "n12" and r["channel"]["field"] == "nodal_displacement" and r["channel"]["component"] == "UX")
        assert tip["value"] == pytest.approx(-number * 15000 * 2.85 / (200e9 * 0.01), rel=1e-10)
        response = client.post(endpoint + "/deformation", headers=headers[0], json=dict(case_id=case["case_id"]))
        assert response.status_code == 200, response.text
        deformation = response.json()
        assert deformation["revision_id"] == revision_id and deformation["compiled_hash"] == status["source"]["compiled_hash"]
        assert deformation["geometry"] == output["geometry"]
        tip_node = next(i for i, node in enumerate(deformation["geometry"]["nodes"]) if node["source_id"] == "n12")
        assert deformation["geometry"]["nodes"][tip_node]["coordinates"] == [3.0, 0.0, 0.0]
        assert deformation["translations"][tip_node][0] == tip["value"]
        mapping = next(m for m in output["members"] if m["source_id"] == "e0")
        response = client.post(endpoint + "/member", headers=headers[0], json=dict(case_id=case["case_id"], analysis_id=mapping["analysis_id"]))
        assert response.status_code == 200, response.text
        member = response.json()
        assert member["member"] == mapping and member["revision_id"] == revision_id
        assert len(member["rows"]) == 12
        assert member["rows"][0]["channel"]["component"] == "I:FX"
        assert member["rows"][0]["value"] == pytest.approx(number * 15000, rel=1e-10)
        assert member["rows"][6]["value"] == pytest.approx(-number * 15000, rel=1e-10)
        assert deformation["geometry"]["nodes"][mapping["node_indices"][0]]["coordinates"][0] == pytest.approx(0.1)
        assert [row for row in rows if row["channel"].get("analysis_entity_id") == mapping["analysis_id"] and row["channel"]["field"] == "member_generalized_end_action"] == member["rows"]
        assert len(deformation["geometry"]["edges"]) == 12
        assert len(deformation["geometry"]["nodes"]) > 13
        assert any(n["coordinates"][0] == pytest.approx(0.1) for n in deformation["geometry"]["nodes"])
        assert any(n["coordinates"][0] == pytest.approx(2.95) for n in deformation["geometry"]["nodes"])

        response = client.post(endpoint + "/iterations", headers=headers[0], json=dict(case_id=case["case_id"], limit=200))
        assert response.status_code == 200, response.text
        assert len(response.json()["rows"]) == case["iterations"]
        assert response.json()["rows"][-1]["load_factor"] == 1.0
        response = client.post(endpoint + "/responses", headers=headers[0], json=dict(case_id=case["case_id"], offset=case["responses"]))
        assert response.status_code == 200 and not response.json()["rows"]
    assert client.post(endpoint + "/responses", headers=headers[2], json=dict(case_id="case:1")).status_code == 404
    assert client.post(endpoint + "/deformation", headers=headers[2], json=dict(case_id="case:1")).status_code == 404
    assert client.post(endpoint + "/member", headers=headers[2], json=dict(case_id="case:1", analysis_id=mapping["analysis_id"])).status_code == 404
    assert client.post(endpoint + "/member", headers=headers[0], json=dict(case_id="case:1", analysis_id="missing")).status_code != 200
    assert client.post(endpoint + "/responses", headers=headers[0], json=dict(case_id="missing")).status_code != 200
    with admin_engine.connect() as conn:
        assert inventory(conn, app.state.artifacts.store.store_id, code="BACKUP_INVALID").jobs >= 1
