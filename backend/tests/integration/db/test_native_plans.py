"""M09 real native capabilities/plans over PostgreSQL RLS, with no HTTP solve route."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select, update

from fea_backend.api.app import create_app
from fea_backend.application.analysis_plans.planner import require_frozen_adapter
from fea_backend.config import Settings
from fea_backend.domain.contracts import PlanInput, PlanPreview
from fea_backend.infrastructure.db.mappings import CredentialRow, MembershipRow, RevisionRow
from fea_backend.infrastructure.identity.tokens import issue_token, token_digest
from fea_backend.solvers.native.adapter import NativeAdapter, NativeOptions
from tests.integration.db.test_preprocessing import pipeline as pipeline

pytestmark = pytest.mark.postgres


def native_request(case_id="case:1"):
    return PlanInput.model_validate(
        {
            "analysis": {
                "kind": "linear_static",
                "case_ids": [case_id],
                "output_fields": ["nodal_translation", "support_force", "member_force"],
                "wall_time_seconds": 30.0,
                "memory_mib": 256.0,
            }
        }
    )


def credential(admin_engine, scope):
    token, credential_id = issue_token(), uuid4()
    with admin_engine.begin() as conn:
        conn.execute(
            insert(CredentialRow).values(
                id=credential_id,
                user_id=scope.principal_id,
                tenant_id=scope.tenant_id,
                kind="local",
                token_hash=token_digest(token),
                scopes=["model:read", "analysis:submit"],
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
    return credential_id, {"Authorization": "Bearer " + token}


def revision_bytes(admin_engine, revision_id):
    with admin_engine.connect() as conn:
        return tuple(
            conn.execute(
                select(
                    RevisionRow.source_bytes,
                    RevisionRow.canonical_bytes,
                    RevisionRow.publication_metadata,
                ).where(RevisionRow.id == revision_id)
            ).one()
        )


def paths(scope, revision_id):
    prefix = f"/api/v1/projects/{scope.project_id}"
    return prefix + "/capabilities", prefix + f"/revisions/{revision_id}/analysis-plan-preview"


def prohibit_execution(*args, **kwargs):
    raise AssertionError("HTTP capabilities/preview must never prepare or solve an analysis")


@pytest.mark.parametrize("kind", ["frame", "truss", "mixed"])
def test_production_native_capabilities_and_preview_do_not_execute_solver(
    app_url, admin_engine, pipeline, cantilever, monkeypatch, kind
):
    _, _, _, scopes, publish = pipeline
    if kind == "truss":
        cantilever["sections"] = [
            {"id": "sec:1", "kind": "truss2d", "material_id": "mat:steel", "A": 0.01}
        ]
        cantilever["elements"] = [
            {
                "id": "truss:1",
                "kind": "truss2d",
                "node_ids": ["node:1", "node:2"],
                "section_id": "sec:1",
            }
        ]
        cantilever["supports"] = [
            {"node_id": "node:1", "fixed_dofs": ["UX", "UY"]},
            {"node_id": "node:2", "fixed_dofs": ["UY"]},
        ]
        cantilever["loads"][0]["force"] = [1000.0, 0.0, 0.0]
    elif kind == "mixed":
        cantilever["nodes"].append({"id": "node:3", "coordinates": [6.0, 0.0, 0.0]})
        cantilever["sections"].append(
            {"id": "sec:truss", "kind": "truss2d", "material_id": "mat:steel", "A": 0.01}
        )
        cantilever["elements"].append(
            {
                "id": "truss:1",
                "kind": "truss2d",
                "node_ids": ["node:2", "node:3"],
                "section_id": "sec:truss",
            }
        )
        cantilever["supports"].append({"node_id": "node:3", "fixed_dofs": ["UY"]})
    published, _ = publish(cantilever)
    revision_id, scope = published.revision.revision_id, scopes[0]
    before = revision_bytes(admin_engine, revision_id)
    _, headers = credential(admin_engine, scope)
    # Registry startup runs actual pinned numerical verification before route-only guards.
    app = create_app(Settings(database_url=app_url, solver_allowlist=("native-2d",)))
    caps_path, preview_path = paths(scope, revision_id)
    with monkeypatch.context() as guard:
        guard.setattr(NativeAdapter, "prepare", prohibit_execution)
        guard.setattr(NativeAdapter, "solve", prohibit_execution)
        with TestClient(app, base_url="http://127.0.0.1") as http:
            advertised = http.get(caps_path, headers=headers)
            assert advertised.status_code == 200, advertised.text
            caps = advertised.json()
            assert len(caps) == 1 and caps[0]["engine"] == "native-2d"
            assert caps[0]["result_stage"] == "raw"
            assert caps[0]["recovery_version"] == "native-recovery/1"
            assert set(caps[0]["verified_rules"][0]["elements"]) == {
                "frame2d:euler_bernoulli",
                "truss2d:linear_axial",
            }
            response = http.post(
                preview_path, headers=headers, json=native_request().model_dump(mode="json")
            )
            assert response.status_code == 200, response.text
            preview = PlanPreview.model_validate(response.json())
            assert preview.code == "PLAN_PREVIEW_READY" and not preview.persisted
            plan = preview.plan
            assert plan is not None and plan.execution is not None
            execution = plan.execution
            assert plan.revision_id == revision_id
            assert plan.revision_hash == published.revision.content_hash
            assert plan.solver.engine == "native-2d"
            assert execution.result_stage == "raw"
            assert execution.result_schema_version == "fea-native-raw/1.0"
            assert execution.postprocessor_version is None
            assert execution.recovery_version == "native-recovery/1"
            assert execution.test_only is False
            assert {
                option.name: option.value for option in execution.settings.solver_options
            } == NativeOptions().model_dump()
            assert execution.budgets.wall_time_seconds == 30.0
            assert execution.budgets.memory_mib == 256.0
            assert all("fixture" not in candidate.engine for candidate in preview.candidates)
            assert (
                http.post(
                    preview_path.removesuffix("analysis-plan-preview") + "solve",
                    headers=headers,
                    json={},
                ).status_code
                == 404
            )
            assert (
                http.post(
                    f"/api/v1/projects/{scope.project_id}/jobs", headers=headers, json={}
                ).status_code
                == 404
            )
    assert revision_bytes(admin_engine, revision_id) == before


def test_actual_native_solve_from_authorized_database_revision_preserves_source(
    app_url, admin_engine, pipeline, cantilever
):
    models, preprocessor, identities, scopes, publish = pipeline
    published, source = publish(cantilever)
    revision_id, scope = published.revision.revision_id, scopes[0]
    before = revision_bytes(admin_engine, revision_id)
    app = create_app(Settings(database_url=app_url, solver_allowlist=("native-2d",)))
    # These direct Python calls use the same RLS-authorized immutable revision as HTTP.
    # Computation is outside the HTTP path and neither publishes a job nor certifies results.
    with TestClient(app, base_url="http://127.0.0.1"):
        service = app.state.analysis_plans
        preview = service.preview(identities[0], scope.project_id, revision_id, native_request())
        assert preview.code == "PLAN_PREVIEW_READY" and preview.plan is not None
        plan = preview.plan
        assert plan.execution is not None
        compiled = preprocessor.compile(
            identities[0], scope.project_id, revision_id, plan.execution.settings.compiler
        ).model
        assert compiled is not None
        available = require_frozen_adapter(plan, compiled, service.registry)
        assert isinstance(available.adapter, NativeAdapter)
        attempt_id = uuid4()
        raw = available.adapter.solve(available.adapter.prepare(compiled, plan), attempt_id)
    data = raw.native_data
    assert data is not None and data.result_stage == "raw" and data.quality_certified is False
    assert raw.attempt_id == attempt_id and data.revision_id == revision_id
    assert data.revision_hash == published.revision.content_hash
    assert data.plan_id == plan.plan_id and data.plan_hash == plan.plan_hash
    assert data.compiled_hash == compiled.compiled_hash
    case = data.cases[0]
    tip_y = next(e.index for e in data.dof_map.entries if (e.node_id, e.dof) == ("node:2", "UY"))
    root_y = next(e.index for e in data.dof_map.entries if (e.node_id, e.dof) == ("node:1", "UY"))
    # Independent Euler-Bernoulli closed form PL^3/(3EI), in canonical SI units.
    expected = -1000.0 * 3.0**3 / (3.0 * 200e9 * 8.33e-6)
    assert case.displacements[tip_y] == pytest.approx(expected, rel=1e-10, abs=1e-13)
    assert case.reactions[root_y] == pytest.approx(1000.0, rel=1e-10, abs=1e-8)
    assert case.measurements.quality_certified is False
    assert case.measurements.energy_basis == "condensed_nodal"
    assert any(issue.code == "RAW_RESULT_UNCERTIFIED" for issue in raw.diagnostics)
    assert (
        models.get_revision(identities[0], scope.project_id, revision_id).source_document.encode()
        == source
    )
    assert revision_bytes(admin_engine, revision_id) == before


@pytest.mark.parametrize("other", [1, 2])
def test_native_preview_cannot_read_another_project_or_tenant_revision(
    app_url, admin_engine, pipeline, cantilever, other
):
    _, _, _, scopes, publish = pipeline
    published, _ = publish(cantilever)
    scope = scopes[other]
    _, headers = credential(admin_engine, scope)
    caps_path, preview_path = paths(scope, published.revision.revision_id)
    with TestClient(
        create_app(Settings(database_url=app_url, solver_allowlist=("native-2d",))),
        base_url="http://127.0.0.1",
    ) as http:
        assert http.get(caps_path, headers=headers).status_code == 200
        response = http.post(
            preview_path, headers=headers, json=native_request().model_dump(mode="json")
        )
        assert response.status_code == 404 and response.json()["code"] == "RESOURCE_NOT_FOUND"


@pytest.mark.parametrize("revoked", ["credential", "membership"])
def test_native_capabilities_and_preview_revalidate_revocation(
    app_url, admin_engine, pipeline, cantilever, revoked
):
    _, _, _, scopes, publish = pipeline
    published, _ = publish(cantilever)
    scope = scopes[0]
    credential_id, headers = credential(admin_engine, scope)
    caps_path, preview_path = paths(scope, published.revision.revision_id)
    with TestClient(
        create_app(Settings(database_url=app_url, solver_allowlist=("native-2d",))),
        base_url="http://127.0.0.1",
    ) as http:
        assert http.get(caps_path, headers=headers).status_code == 200
        assert (
            http.post(
                preview_path, headers=headers, json=native_request().model_dump(mode="json")
            ).json()["plan"]
            is not None
        )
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
        assert http.get(caps_path, headers=headers).status_code == expected
        assert (
            http.post(
                preview_path, headers=headers, json=native_request().model_dump(mode="json")
            ).status_code
            == expected
        )


@pytest.mark.parametrize("unsupported", ["envelope", "shell", "mpc"])
def test_native_preview_rejects_unsupported_revision_features(
    app_url, admin_engine, pipeline, cantilever, unsupported
):
    _, _, _, scopes, publish = pipeline
    request = native_request()
    if unsupported == "envelope":
        cantilever["load_combinations"] = [
            {"id": "combo:env", "kind": "envelope", "cases": [{"case_id": "case:1", "factor": 1.0}]}
        ]
        request = native_request("combo:env")
    elif unsupported == "shell":
        cantilever["nodes"].append({"id": "node:3", "coordinates": [0.0, 1.0, 0.0]})
        cantilever["sections"] = [
            {
                "id": "sec:1",
                "kind": "surface",
                "material_id": "mat:steel",
                "thickness": 0.1,
                "behavior": "Shell-Thin",
            }
        ]
        cantilever["elements"] = [
            {
                "id": "shell:1",
                "kind": "surface",
                "formulation": "Shell-Thin",
                "node_ids": ["node:1", "node:2", "node:3"],
                "section_id": "sec:1",
            }
        ]
    else:
        cantilever["constraints"] = [
            {
                "id": "constraint:1",
                "kind": "Equal",
                "node_ids": ["node:1", "node:2"],
                "dofs": ["UX"],
            }
        ]
    published, _ = publish(cantilever)
    scope = scopes[0]
    _, headers = credential(admin_engine, scope)
    _, preview_path = paths(scope, published.revision.revision_id)
    with TestClient(
        create_app(Settings(database_url=app_url, solver_allowlist=("native-2d",))),
        base_url="http://127.0.0.1",
    ) as http:
        response = http.post(preview_path, headers=headers, json=request.model_dump(mode="json"))
        assert response.status_code == 200, response.text
        preview = PlanPreview.model_validate(response.json())
        assert preview.plan is None and preview.persisted is False
        if unsupported == "envelope":
            assert preview.code == "SOLVER_CAPABILITY_UNSUPPORTED"
            assert any(
                "envelope" in reason
                for candidate in preview.candidates
                for reason in candidate.reasons
            )
        else:
            assert preview.code == "PLAN_MODEL_INVALID"
            assert any(issue.code == "UNSUPPORTED_FEATURE" for issue in preview.issues)
