"""Real PostgreSQL/RLS/credentials; numerical adapter remains explicitly TEST ONLY."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select, update

from fea_backend.api.app import create_app
from fea_backend.application.analysis_plans.service import AnalysisPlanService
from fea_backend.application.security.service import AuthorizationService
from fea_backend.config import Settings
from fea_backend.domain.planning import ResourceLimits
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.mappings import CredentialRow, MembershipRow, RevisionRow
from fea_backend.infrastructure.db.uow import PostgresUnitOfWork
from fea_backend.infrastructure.identity.store import PostgresIdentityStore
from fea_backend.infrastructure.identity.tokens import issue_token, token_digest
from tests.integration.db.test_preprocessing import pipeline as pipeline
from tests.solver_helpers import plan_input, test_registry

pytestmark = pytest.mark.postgres


@pytest.fixture
def planner_service(app_engine):
    return AnalysisPlanService(
        AuthorizationService(PostgresIdentityStore(app_engine)),
        lambda scope: PostgresUnitOfWork(app_engine, scope),
        test_registry(),
        lambda tenant_id: ResourceLimits(wall_time_seconds=15.0, memory_mib=256.0, max_dofs=100),
    )


def test_authorized_plan_from_frozen_revision_is_read_only(
    pipeline,
    planner_service,
    cantilever,
    admin_engine,
):
    _, _, identities, scopes, publish = pipeline
    published, _ = publish(cantilever)
    revision_id = published.revision.revision_id
    with admin_engine.connect() as conn:
        before = tuple(
            conn.execute(
                select(
                    RevisionRow.canonical_bytes,
                    RevisionRow.source_bytes,
                    RevisionRow.publication_metadata,
                ).where(RevisionRow.id == revision_id)
            ).one()
        )
    result = planner_service.preview(identities[0], scopes[0].project_id, revision_id, plan_input())
    again = planner_service.preview(identities[0], scopes[0].project_id, revision_id, plan_input())
    assert result.code == "PLAN_PREVIEW_READY" and result.persisted is False
    assert result.plan.plan_hash == again.plan.plan_hash
    assert result.plan.revision_hash == published.revision.content_hash
    assert result.plan.execution.budgets.wall_time_seconds == 15.0
    assert result.plan.execution.budgets.memory_mib == 256.0
    assert result.plan.execution.test_only
    with admin_engine.connect() as conn:
        after = tuple(
            conn.execute(
                select(
                    RevisionRow.canonical_bytes,
                    RevisionRow.source_bytes,
                    RevisionRow.publication_metadata,
                ).where(RevisionRow.id == revision_id)
            ).one()
        )
    assert before == after


@pytest.mark.parametrize("other", [1, 2])
def test_other_project_or_tenant_cannot_plan_revision(pipeline, planner_service, cantilever, other):
    _, _, identities, scopes, publish = pipeline
    published, _ = publish(cantilever)
    with pytest.raises(BackendError) as error:
        planner_service.preview(
            identities[other],
            scopes[other].project_id,
            published.revision.revision_id,
            plan_input(),
        )
    assert error.value.code == "RESOURCE_NOT_FOUND"


def test_revoked_membership_prevents_plan_and_capability_access(
    pipeline,
    planner_service,
    cantilever,
    admin_engine,
):
    _, _, identities, scopes, publish = pipeline
    published, _ = publish(cantilever)
    scope = scopes[0]
    with admin_engine.begin() as conn:
        conn.execute(
            update(MembershipRow)
            .where(
                MembershipRow.tenant_id == scope.tenant_id,
                MembershipRow.user_id == scope.principal_id,
            )
            .values(active=False)
        )
    for operation in (
        lambda: planner_service.preview(
            identities[0], scope.project_id, published.revision.revision_id, plan_input()
        ),
        lambda: planner_service.capabilities(identities[0], scope.project_id),
    ):
        with pytest.raises(BackendError) as error:
            operation()
        assert error.value.code == "RESOURCE_NOT_FOUND"


@pytest.mark.parametrize(
    "credential_scopes",
    [
        ["model:read", "analysis:submit"],
        ["analysis:submit"],
        ["model:read"],
    ],
)
def test_real_http_production_registry_has_no_fixtures_or_solve_claim(
    app_url,
    admin_engine,
    pipeline,
    cantilever,
    credential_scopes,
):
    _, _, _, scopes, publish = pipeline
    published, _ = publish(cantilever)
    scope, token = scopes[0], issue_token()
    credential_id = uuid4()
    with admin_engine.begin() as conn:
        conn.execute(
            insert(CredentialRow).values(
                id=credential_id,
                user_id=scope.principal_id,
                tenant_id=scope.tenant_id,
                kind="local",
                token_hash=token_digest(token),
                scopes=credential_scopes,
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
    with TestClient(
        create_app(
            Settings(database_url=app_url, solver_allowlist=("fixture-a", "native", "pynite"))
        ),
        base_url="http://127.0.0.1",
    ) as http:
        caps = f"/api/v1/projects/{scope.project_id}/capabilities"
        path = (
            f"/api/v1/projects/{scope.project_id}/revisions/"
            f"{published.revision.revision_id}/analysis-plan-preview"
        )
        headers = {"Authorization": "Bearer " + token}
        response = http.get(caps, headers=headers)
        if "analysis:submit" not in credential_scopes:
            assert response.status_code == 403
            assert (
                http.post(
                    path, headers=headers, json=plan_input().model_dump(mode="json")
                ).status_code
                == 403
            )
            return
        assert response.status_code == 200 and response.json() == []
        response = http.post(path, headers=headers, json=plan_input().model_dump(mode="json"))
        if "model:read" not in credential_scopes:
            assert response.status_code == 403
            return
        assert response.status_code == 200, response.text
        assert response.json()["plan"] is None and response.json()["persisted"] is False
        assert response.json()["code"] == "SOLVER_CAPABILITY_UNSUPPORTED"
        assert http.get(caps).status_code == 401
        assert http.post(path, json=plan_input().model_dump(mode="json")).status_code == 401
        invalid = plan_input().model_dump(mode="json") | {"tenant_id": str(uuid4())}
        assert http.post(path, headers=headers, json=invalid).status_code == 422
        with admin_engine.begin() as conn:
            conn.execute(
                update(CredentialRow)
                .where(CredentialRow.id == credential_id)
                .values(revoked_at=datetime.now(UTC))
            )
        assert http.get(caps, headers=headers).status_code == 401
