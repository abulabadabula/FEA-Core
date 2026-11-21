"""M07 uses real immutable PostgreSQL revisions and M05 runtime authorization."""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select, update

from fea_backend.api.app import create_app
from fea_backend.application.models.preprocessing import RevisionPreprocessor
from fea_backend.application.models.service import ModelService, etag
from fea_backend.application.security.service import AuthorizationService
from fea_backend.config import Settings
from fea_backend.domain.compilation import CompileSettings, PrescribedDisplacement
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.mappings import CredentialRow, MembershipRow, RevisionRow
from fea_backend.infrastructure.db.uow import PostgresUnitOfWork
from fea_backend.infrastructure.identity.store import PostgresIdentityStore
from fea_backend.infrastructure.identity.tokens import issue_token, token_digest
from fea_backend.preprocessing.validation import ModelValidator

pytestmark = pytest.mark.postgres


def test_frozen_deep_diagnostic_pointers_match_persisted_canonical_order(pipeline, cantilever):
    cantilever["nodes"][1]["coordinates"] = [0, 0, 0]
    cantilever["elements"].append({**cantilever["elements"][0], "id": "frame:0"})
    publication, _ = pipeline[4](cantilever)
    locations = {
        (i.entity_ids[0], i.pointer)
        for i in publication.revision.validation.issues
        if i.code == "ZERO_LENGTH_ELEMENT"
    }
    assert locations == {("frame:0", "/elements/0/node_ids"), ("frame:1", "/elements/1/node_ids")}


@pytest.fixture
def pipeline(app_engine, scopes, make_graph):
    graphs = [make_graph(scope) for scope in scopes]
    auth = AuthorizationService(PostgresIdentityStore(app_engine))

    def work(scope):
        return PostgresUnitOfWork(app_engine, scope)

    identities = tuple(
        AuthenticatedIdentity(
            principal_id=s.principal_id,
            kind="local",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )
        for s in scopes
    )
    models = ModelService(auth, work, ModelValidator())
    preprocessor = RevisionPreprocessor(auth, work)

    def publish(document):
        scope = scopes[0]
        branch = graphs[0][2]
        source = json.dumps(document, indent=2).encode()
        draft = models.save_draft(
            identities[0], scope.project_id, branch.branch_id, source, "canonical-si/1", None
        )
        publication = models.publish(
            identities[0],
            scope.project_id,
            branch.branch_id,
            draft.draft.draft_id,
            source,
            "canonical-si/1",
            None,
            if_match=etag("branch", branch.branch_id, 0),
            draft_etag=draft.etag,
        )
        return publication, source

    return models, preprocessor, identities, scopes, publish


def test_persisted_revision_validation_compile_and_settlement_are_read_only(
    pipeline, cantilever, admin_engine
):
    models, pre, identities, scopes, publish = pipeline
    published, source = publish(cantilever)
    revision = published.revision.revision_id
    assert published.revision.validation.deep_validation == "checked"
    with admin_engine.connect() as conn:
        before = tuple(
            conn.execute(
                select(
                    RevisionRow.source_bytes,
                    RevisionRow.canonical_bytes,
                    RevisionRow.publication_metadata,
                ).where(RevisionRow.id == revision)
            ).one()
        )
    report = pre.validate(identities[0], scopes[0].project_id, revision)
    assert report.compilation_ready and not report.analysis_ready
    result = pre.compile(
        identities[0],
        scopes[0].project_id,
        revision,
        CompileSettings(
            prescribed_displacements=(
                PrescribedDisplacement(node_id="node:1", dof="UY", value=0.002),
            )
        ),
    )
    assert result.model.dof_map.entries[1].prescribed_value == 0.002
    assert result.model.revision_id == revision
    assert result.model.revision_hash == published.revision.content_hash
    assert result.model.canonical_snapshot == before[1]
    assert (
        models.get_revision(identities[0], scopes[0].project_id, revision).source_document.encode()
        == source
    )
    with admin_engine.connect() as conn:
        after = tuple(
            conn.execute(
                select(
                    RevisionRow.source_bytes,
                    RevisionRow.canonical_bytes,
                    RevisionRow.publication_metadata,
                ).where(RevisionRow.id == revision)
            ).one()
        )
    assert after == before


@pytest.mark.parametrize("other", [1, 2])
def test_cross_project_revision_validate_compile_rejected(pipeline, cantilever, other):
    _, pre, identities, scopes, publish = pipeline
    published, _ = publish(cantilever)
    for operation in (pre.validate, pre.compile):
        with pytest.raises(BackendError) as error:
            operation(identities[other], scopes[other].project_id, published.revision.revision_id)
        assert error.value.code == "RESOURCE_NOT_FOUND"


def test_geometry_error_persists_as_diagnosis_but_never_compiles(pipeline, cantilever):
    _, pre, identities, scopes, publish = pipeline
    cantilever["nodes"][1]["coordinates"] = [0, 0, 0]
    published, _ = publish(cantilever)
    assert published.revision.validation.structurally_valid
    assert published.revision.validation.analysis_ready is False
    assert any(i.code == "ZERO_LENGTH_ELEMENT" for i in published.revision.validation.issues)
    result = pre.compile(identities[0], scopes[0].project_id, published.revision.revision_id)
    assert result.model is None and not result.report.compilation_ready


def test_revoked_membership_cannot_compile_captured_revision(pipeline, cantilever, admin_engine):
    _, pre, identities, scopes, publish = pipeline
    published, _ = publish(cantilever)
    with admin_engine.begin() as conn:
        conn.execute(
            update(MembershipRow)
            .where(MembershipRow.user_id == scopes[0].principal_id)
            .values(active=False)
        )
    with pytest.raises(BackendError) as error:
        pre.compile(identities[0], scopes[0].project_id, published.revision.revision_id)
    assert error.value.code == "RESOURCE_NOT_FOUND"


@pytest.mark.parametrize("invalid", [False, True])
def test_authenticated_http_compilation_from_real_revision(
    app_url, admin_engine, pipeline, cantilever, invalid
):
    _, _, _, scopes, publish = pipeline
    if invalid:
        cantilever["nodes"][1]["coordinates"] = [0, 0, 0]
    published, _ = publish(cantilever)
    scope = scopes[0]
    token = issue_token()
    with admin_engine.begin() as conn:
        conn.execute(
            insert(CredentialRow).values(
                id=uuid4(),
                user_id=scope.principal_id,
                tenant_id=scope.tenant_id,
                kind="local",
                token_hash=token_digest(token),
                scopes=["model:read"],
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
    with TestClient(
        create_app(Settings(database_url=app_url)), base_url="http://127.0.0.1"
    ) as http:
        prefix = f"/api/v1/projects/{scope.project_id}/revisions/{published.revision.revision_id}"
        headers = {"Authorization": "Bearer " + token}
        report = http.post(prefix + "/validation", json={}, headers=headers)
        assert report.status_code == 200 and report.json()["analysis_ready"] is False
        result = http.post(prefix + "/compilation", json={}, headers=headers)
        assert result.status_code == (422 if invalid else 200), result.text
        if invalid:
            assert result.json()["model"] is None
            assert any(
                i["code"] == "ZERO_LENGTH_ELEMENT" for i in result.json()["report"]["issues"]
            )
        else:
            assert len(result.json()["model"]["dof_map"]["entries"]) == 6
            assert result.headers["etag"] == '"' + result.json()["model"]["compiled_hash"] + '"'
        assert http.post(prefix + "/compilation", json={}).status_code == 401
        assert (
            http.post(prefix + "/compilation", json={"max_nodes": 0}, headers=headers).status_code
            == 422
        )
        assert (
            http.post(
                prefix + "/compilation", json={"principal_id": str(uuid4())}, headers=headers
            ).status_code
            == 422
        )
