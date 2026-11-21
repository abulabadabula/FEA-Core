"""Real PG -> isolated native Worker -> bounded mass context/SDK and policy failure."""

import copy
from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy import update

from fea_backend.domain.execution import PublishedModalResult
from fea_backend.domain.modal import ModalContributionQuery, ModalReferenceQuery
from fea_backend.domain.models import CanonicalModel
from fea_backend.infrastructure.db.mappings import CredentialRow
from fea_backend.infrastructure.identity.tokens import token_digest
from fea_backend.sdk import FEAClient
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from tests.contracts.test_modal_pipeline import modal_request
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_http_streams import network as network
from tests.integration.db.test_r11_modal import assert_absent
from tests.integration.db.test_r11_modal import http as http
from tests.integration.db.test_r11_modal import jobs as jobs
from tests.integration.db.test_r11_modal import modal_store as modal_store
from tests.integration.db.test_r11_modal import pipeline as pipeline
from tests.integration.db.test_r11_modal import registry as registry

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def seed_mass_job(http, pipeline, action, modes=1, mixed=False):
    source = benchmark_model()
    source["loads"][0]["force"] = [0, -9810, 0]
    request = modal_request().model_dump(mode="json")
    request["settings"]["modal"]["settings"]["modes"] = modes
    request["settings"]["modal"]["coverage"] = dict(
        directions=["UX"], minimum_ratio=0.9, insufficient=action
    )
    if mixed:
        source["materials"][0]["mass_density"] = 7850
        source["load_patterns"][0]["self_weight_multiplier"] = 0
        request["settings"]["modal"]["mass"] = dict(
            element_self_mass=True,
            nodal=[dict(node_id="node:j", mass_kg=1000)],
            load_patterns=[dict(pattern_id="pattern:1", factor=1)],
            projection=[0, -1, 0],
            gravity_m_s2=9.81,
        )
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(source).model_dump(mode="json")
    )
    response = http[0].post(
        prefix + "/analysis-plans",
        headers=http[1][0],
        json=dict(revision_id=revision, request=request),
    )
    assert response.status_code == 201, response.text
    plan = response.json()["plan"]
    job = http[0].post(
        prefix + "/analysis-jobs",
        headers={**http[1][0], "Idempotency-Key": "r12-mass-" + action},
        json=dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"]),
    )
    assert job.status_code == 202, job.text
    return prefix, plan, job.json()


@pytest.mark.parametrize("action", ["warn", "reject", "met"])
def test_real_mass_trace_coverage_context_and_sdk(
    http, pipeline, network, admin_engine, monkeypatch, action
):
    prefix, plan, job = seed_mass_job(
        http,
        pipeline,
        "warn" if action == "met" else action,
        modes=3 if action == "met" else 1,
        mixed=action == "met",
    )
    client, headers, worker, _ = http
    value = worker.tick()
    if action == "reject":
        assert not isinstance(value, PublishedModalResult), value
        assert_absent(admin_engine, job["job_id"])
        state = client.get(prefix + f"/analysis-jobs/{job['job_id']}", headers=headers[0]).json()
        assert state["state"] == "failed" and state["error_code"] == "MODAL_COVERAGE_INSUFFICIENT"
        return
    assert isinstance(value, PublishedModalResult), value
    url = prefix + f"/results/{value.result_id}"
    context = client.get(url + "/modal-context", headers=headers[0])
    assert context.status_code == 200, context.text
    assert context.headers["Cache-Control"] == "private, no-store"
    c = context.json()
    assert c["mass"]["coverage"]["status"] == ("met" if action == "met" else "insufficient")
    assert c["mass"]["mass_hash"] == plan["execution"]["modal"]["mass_hash"]
    assert c["mass"]["dependency_hash"] == plan["execution"]["modal"]["modal_dependency_hash"]
    rows, offset = [], 0
    while True:
        response = client.post(
            url + "/modal-contributions", headers=headers[0], json=dict(offset=offset, limit=1)
        )
        assert response.status_code == 200, response.text
        page = response.json()
        assert page["context"] == c
        rows.extend(page["rows"])
        offset = page["next_offset"]
        if offset is None:
            break
    assert [r["index"] for r in rows] == list(range(c["mass"]["contribution_count"]))
    assert [
        {k: v for k, v in r.items() if k not in {"index", "original_source_id"}} for r in rows
    ] == plan["execution"]["modal"]["mass_contributions"]
    if action == "met":
        assert {r["origin"] for r in rows} == {"nodal", "density", "load"}
        # Explicit synthetic beam: 7850 kg/m3 * .01 m2 * 3 m, plus two 1000 kg sources.
        assert sum(r["mass_kg"] for r in rows) == pytest.approx(2235.5)
        ux = c["provenance"]["summary"]["direction_mass"][0]
        assert ux["represented_mass_kg"] == pytest.approx(2235.5)
        assert ux["accessible_mass_kg"] == pytest.approx(2117.75)
    reference = dict(
        revision_id=str(value.revision_id),
        input=plan["execution"]["modal"]["analysis"],
        input_hash=c["mass"]["input_hash"],
        mass_hash=c["mass"]["mass_hash"],
        dependency_hash=c["mass"]["dependency_hash"],
        compiled_hash=c["provenance"]["compiled_hash"],
        mesh_hash=None,
        implementation_hash=c["provenance"]["implementation_hash"],
    )
    verified = client.post(url + "/modal-reference", headers=headers[0], json=reference)
    assert verified.status_code == 200 and verified.json() == c
    assert verified.headers["Cache-Control"] == "private, no-store"
    for field in (
        "revision_id",
        "input_hash",
        "mass_hash",
        "dependency_hash",
        "compiled_hash",
        "mesh_hash",
        "implementation_hash",
        "input",
    ):
        bad = copy.deepcopy(reference)
        if field == "input":
            bad[field]["settings"]["modes"] = 2
        else:
            bad[field] = str(UUID(int=999)) if field == "revision_id" else "sha256:" + "0" * 64
        denied = client.post(url + "/modal-reference", headers=headers[0], json=bad)
        assert denied.status_code == 409 and denied.json()["code"] == "MODAL_REFERENCE_MISMATCH"
    with monkeypatch.context() as patch:
        patch.setattr(
            "fea_backend.solvers.native.advanced3d.common.source_hash", lambda: "sha256:" + "0" * 64
        )
        assert (
            client.post(url + "/modal-reference", headers=headers[0], json=reference).json()["code"]
            == "MODAL_REFERENCE_MISMATCH"
        )
        assert client.get(url + "/modal-context", headers=headers[0]).status_code == 200
    token = headers[0]["Authorization"].removeprefix("Bearer ")
    with FEAClient(str(network[0].base_url).rstrip("/"), token) as sdk:
        assert (
            sdk.modal_context(pipeline[3][0].project_id, value.result_id).model_dump(mode="json")
            == c
        )
        assert (
            sdk.modal_contributions(
                pipeline[3][0].project_id, value.result_id, ModalContributionQuery()
            )
            .rows[0]
            .mass_kg
            == rows[0]["mass_kg"]
        )
        assert (
            sdk.verify_modal_reference(
                pipeline[3][0].project_id,
                value.result_id,
                ModalReferenceQuery.model_validate(reference),
            ).model_dump(mode="json")
            == c
        )
    assert client.get(url + "/modal-context", headers=headers[2]).status_code == 404
    with admin_engine.begin() as conn:
        conn.execute(
            update(CredentialRow)
            .where(CredentialRow.token_hash == token_digest(token))
            .values(scopes=["model:read", "results:read"])
        )
    assert (
        client.get(prefix + f"/analysis-plans/{plan['plan_id']}", headers=headers[0]).status_code
        == 403
    )
    assert client.get(url + "/modal-context", headers=headers[0]).status_code == 200
    with admin_engine.begin() as conn:
        conn.execute(
            update(CredentialRow)
            .where(CredentialRow.token_hash == token_digest(token))
            .values(revoked_at=datetime.now(UTC))
        )
    assert client.get(url + "/modal-context", headers=headers[0]).status_code == 401
    assert client.post(url + "/modal-contributions", headers=headers[0], json={}).status_code == 401
