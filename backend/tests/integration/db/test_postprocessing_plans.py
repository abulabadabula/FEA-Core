"""Shared postprocessing over an authorized immutable PG revision, outside HTTP solve."""

import pytest
from fastapi.testclient import TestClient

from fea_backend.api.app import create_app
from fea_backend.application.analysis_plans.planner import require_frozen_adapter
from fea_backend.config import Settings
from fea_backend.domain.contracts import PlanInput, PlanPreview, ResultManifest
from fea_backend.domain.results import PostprocessSettings
from fea_backend.postprocessing.version import implementation_hash
from fea_backend.solvers.native.adapter import NativeAdapter
from tests.integration.db.test_native_plans import (
    credential,
    paths,
    prohibit_execution,
    revision_bytes,
)
from tests.integration.db.test_preprocessing import pipeline as pipeline

pytestmark = pytest.mark.postgres


def request():
    return PlanInput.model_validate(
        dict(
            analysis=dict(
                kind="linear_static",
                case_ids=["case:1"],
                output_fields=[
                    "nodal_translation",
                    "support_force",
                    "member_force",
                    "member_displacement",
                ],
                wall_time_seconds=30,
                memory_mib=256,
            ),
            settings=dict(postprocessing=PostprocessSettings()),
        )
    )


def test_http_preview_freezes_shared_policy_and_code_without_normalizing(
    app_url,
    admin_engine,
    pipeline,
    cantilever,
    monkeypatch,
):
    _, _, _, scopes, publish = pipeline
    published, _ = publish(cantilever)
    scope, revision = scopes[0], published.revision.revision_id
    before = revision_bytes(admin_engine, revision)
    _, headers = credential(admin_engine, scope)
    _, path = paths(scope, revision)
    app = create_app(Settings(database_url=app_url, solver_allowlist=("native-2d",)))
    with monkeypatch.context() as guard:
        guard.setattr(NativeAdapter, "normalize_results", prohibit_execution)
        with TestClient(app, base_url="http://127.0.0.1") as http:
            response = http.post(path, headers=headers, json=request().model_dump(mode="json"))
            assert response.status_code == 200, response.text
            plan = PlanPreview.model_validate(response.json()).plan
            assert plan is not None
            frozen = plan.execution.settings.postprocessing
            assert (
                frozen.version == "fea-post/1"
                and frozen.implementation_hash == implementation_hash()
            )
            assert frozen.policy == PostprocessSettings().policy
            assert not plan.execution.test_only and plan.execution.result_stage == "raw"
    assert revision_bytes(admin_engine, revision) == before


def test_authorized_revision_raw_solve_and_shared_quality_preserve_source(
    app_url,
    admin_engine,
    pipeline,
    cantilever,
):
    _, pre, identities, scopes, publish = pipeline
    published, _ = publish(cantilever)
    scope, revision = scopes[0], published.revision.revision_id
    before = revision_bytes(admin_engine, revision)
    app = create_app(Settings(database_url=app_url, solver_allowlist=("native-2d",)))
    with TestClient(app, base_url="http://127.0.0.1"):
        service = app.state.analysis_plans
        plan = service.preview(identities[0], scope.project_id, revision, request()).plan
        assert plan is not None
        model = pre.compile(
            identities[0], scope.project_id, revision, plan.execution.settings.compiler
        ).model
        assert model is not None
        adapter = require_frozen_adapter(plan, model, service.registry).adapter
        from uuid import uuid4

        raw = adapter.solve(adapter.prepare(model, plan), uuid4())
        manifest = ResultManifest(
            result_id=uuid4(),
            revision_id=revision,
            plan_id=plan.plan_id,
            attempt_id=raw.attempt_id,
            engine=plan.solver.engine,
            engine_version=plan.solver.engine_version,
            adapter_version=plan.solver.adapter_version,
            artifacts=(),
        )
        result = adapter.normalize_results(raw, manifest, model=model, plan=plan)
    assert result.quality == "passed"
    assert result.normalization.revision_hash == published.revision.content_hash
    assert result.normalization.plan_hash == plan.plan_hash
    assert result.manifest.postprocessor_version == "fea-post/1"
    assert not result.normalization.quality.design_code_checked
    assert revision_bytes(admin_engine, revision) == before


def test_http_rejects_unverified_postprocessor_version_and_loosened_thresholds(
    app_url,
    admin_engine,
    pipeline,
    cantilever,
):
    _, _, _, scopes, publish = pipeline
    published, _ = publish(cantilever)
    _, headers = credential(admin_engine, scopes[0])
    _, path = paths(scopes[0], published.revision.revision_id)
    with TestClient(
        create_app(Settings(database_url=app_url, solver_allowlist=("native-2d",))),
        base_url="http://127.0.0.1",
    ) as http:
        for change in (dict(version="future"), dict(policy=dict(failure_relative=0.1))):
            body = request().model_dump(mode="json")
            body["settings"]["postprocessing"].update(change)
            assert http.post(path, headers=headers, json=body).status_code == 422
