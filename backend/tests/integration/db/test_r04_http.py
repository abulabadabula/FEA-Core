"""Real authorized HTTP error envelopes, frozen revisions and deployment caps."""

import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import update

from fea_backend.domain.models import CanonicalModel
from fea_backend.infrastructure.db.mappings import CredentialRow, MembershipRow
from fea_backend.solvers.native.plane_verification import benchmark_model
from fea_backend.solvers.registry import production_registry
from tests.contracts.test_r03_sections import document
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_native_plans import credential, native_request

pytestmark = pytest.mark.postgres


@pytest.fixture(scope="session")
def registry():
    return production_registry(("native-2d", "native-plane-2d"))


def test_r04_plan_error_preserves_entity_pointer_code_and_trace(http, pipeline):
    client, headers, _, _ = http
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(benchmark_model()).model_dump(mode="json")
    )
    request = native_request().model_dump(mode="json")  # Member field on pure Area.
    response = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=request),
    )
    assert response.status_code == 422
    payload = response.json()
    assert payload["code"] == "SOLVER_CAPABILITY_UNSUPPORTED"
    assert payload["trace_id"] == response.headers["X-Request-ID"]
    assert any(
        i["pointer"] == "/elements/0" and i["entity_ids"] == ["e:0"] for i in payload["issues"]
    )
    request["analysis"]["output_fields"] = ["nodal_translation", "plane_stress"]
    request["settings"]["max_dofs"] = 1
    response = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=request),
    )
    assert response.status_code == 422
    assert response.json()["issues"][0]["pointer"] == "/settings/max_dofs"
    request["settings"]["max_dofs"] = 50000
    request["solver"] = dict(
        mode="explicit", engine="native-plane-2d", engine_version="absent", adapter_version="absent"
    )
    response = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=request),
    )
    assert response.status_code == 503
    assert response.json()["code"] == "SOLVER_VERSION_UNAVAILABLE"
    assert any(
        i["pointer"] == "/solver" and i["code"] == "SOLVER_VERSION_UNAVAILABLE"
        for i in response.json()["issues"]
    )


def test_r04_missing_section_parameter_keeps_source_pointer_and_draft(http, pipeline):
    client, headers, _, _ = http
    prefix = f"/api/v1/projects/{pipeline[3][0].project_id}"
    created = client.post(
        prefix + "/models", headers=headers[0], json=dict(name="Synthetic missing J", dimension=3)
    )
    assert created.status_code == 201
    value = document()
    del value["library"]["sections"][0]["torsion"]
    source = dict(
        source_document=json.dumps(value),
        source_profile="frontend-fea3d-workspace-v1",
        base_revision_id=None,
    )
    branch = prefix + f"/branches/{created.json()['branch']['branch_id']}"
    draft = client.post(branch + "/drafts", headers=headers[0], json=source)
    assert draft.status_code == 201
    response = client.post(
        branch + "/revisions",
        headers={**headers[0], "If-Match": created.headers["ETag"]},
        json={
            **source,
            "draft_id": draft.json()["draft"]["draft_id"],
            "draft_etag": draft.headers["ETag"],
        },
    )
    assert response.status_code == 422
    assert response.json()["code"] == "REVISION_INPUT_INVALID"
    assert any(
        i["pointer"] == "/library/sections/0/J" and i["code"] == "SECTION_PROPERTY_MISSING"
        for i in response.json()["issues"]
    )
    assert response.json()["trace_id"] == response.headers["X-Request-ID"]


@pytest.mark.parametrize("revoked", ["credential", "membership"])
def test_r04_caps_and_plans_keep_cross_project_and_revocation_boundaries(
    http, pipeline, admin_engine, revoked
):
    client, headers, _, _ = http
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(benchmark_model()).model_dump(mode="json")
    )
    scope = pipeline[3][0]
    credential_id, authorized = credential(admin_engine, scope)
    assert client.get(prefix + "/capabilities", headers=authorized).status_code == 200
    other = f"/api/v1/projects/{pipeline[3][1].project_id}"
    body = dict(revision_id=revision, request=native_request().model_dump(mode="json"))
    assert client.post(other + "/analysis-plans", headers=headers[1], json=body).status_code == 404
    with admin_engine.begin() as conn:
        if revoked == "credential":
            conn.execute(
                update(CredentialRow)
                .where(CredentialRow.id == credential_id)
                .values(revoked_at=datetime.now(UTC))
            )
        else:
            conn.execute(
                update(MembershipRow)
                .where(
                    MembershipRow.tenant_id == scope.tenant_id,
                    MembershipRow.user_id == scope.principal_id,
                )
                .values(active=False)
            )
    expected = 401 if revoked == "credential" else 404
    assert client.get(prefix + "/capabilities", headers=authorized).status_code == expected
    assert (
        client.post(prefix + "/analysis-plans", headers=authorized, json=body).status_code
        == expected
    )
