"""Real PG RLS revisions -> verified spatial plans, with compute outside HTTP."""

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from fea_backend.api.app import create_app
from fea_backend.application.analysis_plans.planner import require_frozen_adapter
from fea_backend.config import Settings
from fea_backend.domain.contracts import PlanPreview
from fea_backend.domain.models import CanonicalModel
from fea_backend.infrastructure.db.mappings import CredentialRow, MembershipRow
from fea_backend.solvers.pynite_adapter.adapter import PyniteAdapter, PyniteOptions
from fea_backend.solvers.pynite_adapter.verification import benchmark_model
from tests.integration.db.test_native_plans import (
    credential,
    native_request,
    paths,
    prohibit_execution,
    revision_bytes,
)
from tests.integration.db.test_preprocessing import pipeline as base_pipeline  # noqa: F401

pytestmark = pytest.mark.postgres


@pytest.fixture
def pipeline(base_pipeline):  # noqa: F811 -- pytest resolves the imported fixture by name
    models, preprocessor, identities, scopes, _ = base_pipeline
    created = models.create(identities[0], scopes[0].project_id, "Synthetic spatial model", 3)

    def publish(value):
        source = json.dumps(value, indent=2).encode()
        draft = models.save_draft(
            identities[0],
            scopes[0].project_id,
            created.branch.branch_id,
            source,
            "canonical-si/1",
            None,
        )
        result = models.publish(
            identities[0],
            scopes[0].project_id,
            created.branch.branch_id,
            draft.draft.draft_id,
            source,
            "canonical-si/1",
            None,
            if_match=created.etag,
            draft_etag=draft.etag,
        )
        return result, source

    return models, preprocessor, identities, scopes, publish


def document():
    return CanonicalModel.model_validate(benchmark_model()).model_dump(mode="json")


def test_spatial_http_capabilities_and_plan_do_not_execute(
    app_url, admin_engine, pipeline, monkeypatch
):
    _, _, _, scopes, publish = pipeline
    published, _ = publish(document())
    scope, revision = scopes[0], published.revision.revision_id
    before = revision_bytes(admin_engine, revision)
    _, headers = credential(admin_engine, scope)
    caps_path, preview_path = paths(scope, revision)
    app = create_app(Settings(database_url=app_url, solver_allowlist=("native-2d", "pynite-3d")))
    with monkeypatch.context() as guard:
        guard.setattr(PyniteAdapter, "prepare", prohibit_execution)
        guard.setattr(PyniteAdapter, "solve", prohibit_execution)
        with TestClient(app, base_url="http://127.0.0.1") as http:
            response = http.get(caps_path, headers=headers)
            assert response.status_code == 200
            caps = response.json()
            assert [c["engine"] for c in caps] == ["native-2d", "pynite-3d"]
            assert caps[1]["raw_schema_version"] == "fea-pynite-raw/1.0"
            response = http.post(
                preview_path, headers=headers, json=native_request().model_dump(mode="json")
            )
            assert response.status_code == 200, response.text
            preview = PlanPreview.model_validate(response.json())
            assert preview.code == "PLAN_PREVIEW_READY" and not preview.persisted
            plan = preview.plan
            assert plan is not None and plan.revision_id == revision
            assert plan.solver.engine == "pynite-3d" and plan.solver.engine_version == "3.2.0"
            assert plan.execution.result_stage == "raw" and not plan.execution.test_only
            assert plan.execution.result_schema_version == "fea-pynite-raw/1.0"
            assert plan.execution.postprocessor_version is None
            assert {
                o.name: o.value for o in plan.execution.settings.solver_options
            } == PyniteOptions().model_dump()
            assert (
                http.post(
                    preview_path.removesuffix("analysis-plan-preview") + "solve",
                    headers=headers,
                    json={},
                ).status_code
                == 404
            )
    assert revision_bytes(admin_engine, revision) == before


def test_real_spatial_solve_from_authorized_frozen_database_revision(
    app_url, admin_engine, pipeline
):
    models, preprocessor, identities, scopes, publish = pipeline
    published, source = publish(document())
    scope, revision = scopes[0], published.revision.revision_id
    before = revision_bytes(admin_engine, revision)
    app = create_app(Settings(database_url=app_url, solver_allowlist=("pynite-3d",)))
    with TestClient(app, base_url="http://127.0.0.1"):
        service = app.state.analysis_plans
        preview = service.preview(identities[0], scope.project_id, revision, native_request())
        plan = preview.plan
        assert plan is not None
        model = preprocessor.compile(
            identities[0], scope.project_id, revision, plan.execution.settings.compiler
        ).model
        assert model is not None
        available = require_frozen_adapter(plan, model, service.registry)
        attempt = uuid4()
        raw = available.adapter.solve(available.adapter.prepare(model, plan), attempt)
    data = raw.spatial_data
    assert data is not None and not data.quality_certified
    assert data.revision_id == revision and raw.attempt_id == attempt
    assert data.plan_id == plan.plan_id and data.plan_hash == plan.plan_hash
    assert data.revision_hash == published.revision.content_hash
    assert data.cases[0].displacements[7] == pytest.approx(-0.005625, rel=2e-11)
    assert data.cases[0].reactions[1] == pytest.approx(1000, abs=1e-8)
    assert (
        models.get_revision(identities[0], scope.project_id, revision).source_document.encode()
        == source
    )
    assert revision_bytes(admin_engine, revision) == before


@pytest.mark.parametrize("other", [1, 2])
def test_spatial_preview_cannot_read_other_project_or_tenant(
    app_url, admin_engine, pipeline, other
):
    _, _, _, scopes, publish = pipeline
    published, _ = publish(document())
    _, headers = credential(admin_engine, scopes[other])
    _, path = paths(scopes[other], published.revision.revision_id)
    with TestClient(
        create_app(Settings(database_url=app_url, solver_allowlist=("pynite-3d",))),
        base_url="http://127.0.0.1",
    ) as http:
        response = http.post(path, headers=headers, json=native_request().model_dump(mode="json"))
        assert response.status_code == 404 and response.json()["code"] == "RESOURCE_NOT_FOUND"


@pytest.mark.parametrize("revoked", ["credential", "membership"])
def test_spatial_preview_rechecks_revocation(app_url, admin_engine, pipeline, revoked):
    _, _, _, scopes, publish = pipeline
    published, _ = publish(document())
    scope = scopes[0]
    credential_id, headers = credential(admin_engine, scope)
    caps, path = paths(scope, published.revision.revision_id)
    with TestClient(
        create_app(Settings(database_url=app_url, solver_allowlist=("pynite-3d",))),
        base_url="http://127.0.0.1",
    ) as http:
        assert http.get(caps, headers=headers).status_code == 200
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
        assert http.get(caps, headers=headers).status_code == expected
        assert (
            http.post(
                path, headers=headers, json=native_request().model_dump(mode="json")
            ).status_code
            == expected
        )


@pytest.mark.parametrize("unsupported", ["envelope", "translation_release", "modal"])
def test_spatial_preview_rejects_features_outside_verified_subset(app_url, pipeline, unsupported):
    _, _, identities, scopes, publish = pipeline
    value, request = document(), native_request()
    if unsupported == "envelope":
        value["load_combinations"] = [
            dict(id="combo:env", kind="envelope", cases=[dict(case_id="case:1", factor=1)])
        ]
        request = native_request("combo:env")
    elif unsupported == "translation_release":
        value["elements"][0]["releases_i"] = ["UX"]
    else:
        request = request.model_copy(
            update={"analysis": request.analysis.model_copy(update={"kind": "modal"})}
        )
    published, _ = publish(value)
    with TestClient(
        create_app(Settings(database_url=app_url, solver_allowlist=("pynite-3d",))),
        base_url="http://127.0.0.1",
    ) as http:
        report = http.app.state.analysis_plans.preview(
            identities[0], scopes[0].project_id, published.revision.revision_id, request
        )
        assert report.plan is None
        assert report.code in {
            "PLAN_MODEL_INVALID",
            "SOLVER_CAPABILITY_UNSUPPORTED",
            "PLAN_CASE_INVALID",
        }
