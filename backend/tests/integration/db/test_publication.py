"""Real application services + restricted PostgreSQL; all inputs are synthetic."""

import copy
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.exc import IntegrityError

from fea_backend.api.app import create_app
from fea_backend.application.models.service import ModelService, etag
from fea_backend.application.projects.service import ProjectService
from fea_backend.application.security.service import AuthorizationService
from fea_backend.config import Settings
from fea_backend.domain.models import CanonicalModel, Issue
from fea_backend.domain.security import ACTIONS, AuthenticatedIdentity
from fea_backend.domain.serialization import canonical_bytes, digest
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.mappings import (
    BranchRow,
    CredentialRow,
    MembershipRow,
    ModelRow,
    ProjectMembershipRow,
    ProjectRow,
    RevisionRow,
)
from fea_backend.infrastructure.db.project_directory import PostgresProjectDirectory
from fea_backend.infrastructure.db.uow import PostgresUnitOfWork
from fea_backend.infrastructure.identity.admin import IdentityAdministrator
from fea_backend.infrastructure.identity.store import PostgresIdentityStore
from fea_backend.infrastructure.identity.tokens import issue_token, token_digest

pytestmark = pytest.mark.postgres
ROOT = Path(__file__).resolve().parents[3]


def test_deleted_project_refuses_new_service_credentials(workflow, admin_engine):
    _, projects, identities, scopes = workflow
    projects.delete(identities[0], scopes[0].project_id)
    with pytest.raises(BackendError) as error:
        IdentityAdministrator(admin_engine).issue_service(scopes[0], frozenset({"model:read"}))
    assert error.value.code == "ACTION_FORBIDDEN"


@pytest.mark.parametrize(
    "problem, code, pointer",
    [
        ("version", "SCHEMA_VERSION_UNSUPPORTED", "/schema_version"),
        ("reference", "REFERENCE_NOT_FOUND", "/elements/0/node_ids/1"),
    ],
)
def test_draft_preserves_precise_canonical_diagnostics(
    workflow, cantilever, problem, code, pointer
):
    models, _, identities, scopes = workflow
    identity, project = identities[0], scopes[0].project_id
    created = models.create(identity, project, "Incomplete canonical input", 2)
    if problem == "version":
        cantilever["schema_version"] = "fea-model/99"
    else:
        cantilever["elements"][0]["node_ids"][1] = "node:missing"
    saved = models.save_draft(
        identity,
        project,
        created.branch.branch_id,
        json.dumps(cantilever).encode(),
        "canonical-si/1",
        None,
    )
    assert not saved.validation.structurally_valid
    assert any(i.code == code and i.pointer == pointer for i in saved.validation.issues)


@pytest.mark.parametrize(
    "role, writable", [("viewer", False), ("analyst", False), ("editor", True)]
)
def test_application_role_checks_and_project_discovery(workflow, admin_engine, role, writable):
    models, projects, identities, scopes = workflow
    identity, scope = identities[0], scopes[0]
    with admin_engine.begin() as conn:
        conn.execute(
            update(MembershipRow)
            .where(MembershipRow.user_id == identity.principal_id)
            .values(role=role)
        )
        conn.execute(
            insert(ProjectMembershipRow).values(
                tenant_id=scope.tenant_id,
                project_id=scope.project_id,
                user_id=identity.principal_id,
                role=role,
            )
        )
    assert [p.project_id for p in projects.list(identity, scope.tenant_id).items] == [
        scope.project_id
    ]
    assert projects.get(identity, scope.project_id).project_id == scope.project_id
    if writable:
        created = models.create(identity, scope.project_id, "Editor model", 2)
        assert (
            models.rename(identity, scope.project_id, created.model.model_id, "Renamed").name
            == "Renamed"
        )
        assert created.model.model_id in {
            m.model_id for m in models.list(identity, scope.project_id)
        }
    else:
        with pytest.raises(BackendError) as failure:
            models.create(identity, scope.project_id, "Forbidden model", 2)
        assert failure.value.code == "ACTION_FORBIDDEN"
    with pytest.raises(BackendError) as failure:
        projects.create(identity, scope.tenant_id, "Not tenant admin")
    assert failure.value.code == "ACTION_FORBIDDEN"


def test_physical_delete_is_not_a_runtime_operation(workflow, app_engine):
    scope = workflow[3][0]
    with PostgresUnitOfWork(app_engine, scope) as uow:
        result = uow.projects.session.execute(
            text("DELETE FROM fea.projects WHERE id=:id"), {"id": scope.project_id}
        )
        assert result.rowcount == 0
        assert uow.projects.get().project_id == scope.project_id


def test_composite_fk_still_rejects_cross_project_without_rls(workflow, admin_engine):
    # Operator-only test isolates the relational FK from M06's earlier RLS rejection.
    scope, other = workflow[3][:2]
    with admin_engine.connect() as conn:
        foreign_model = conn.scalar(
            select(ModelRow.id).where(ModelRow.project_id == other.project_id)
        )
    with pytest.raises(IntegrityError) as failure:
        with admin_engine.begin() as conn:
            conn.execute(
                insert(BranchRow).values(
                    id=uuid4(),
                    tenant_id=scope.tenant_id,
                    project_id=scope.project_id,
                    model_id=foreign_model,
                    name="Foreign model",
                )
            )
    assert failure.value.orig.sqlstate == "23503"


def test_direct_draft_json_still_uses_controlled_publication(workflow, cantilever, app_engine):
    models, _, identities, scopes = workflow
    identity, scope = identities[0], scopes[0]
    created = models.create(identity, scope.project_id, "Direct draft", 2)
    with PostgresUnitOfWork(app_engine, scope) as uow:
        draft = uow.drafts.create(created.model.model_id, created.branch.branch_id, cantilever)
        uow.commit()
    source = json.dumps(cantilever).encode()
    result = models.publish(
        identity,
        scope.project_id,
        created.branch.branch_id,
        draft.draft_id,
        source,
        "canonical-si/1",
        None,
        if_match=created.etag,
        draft_etag=etag("draft", draft.draft_id, draft.version),
    )
    assert result.revision.validation.structurally_valid
    assert not result.revision.validation.analysis_ready


def test_wrong_dimension_and_other_model_candidates_rejected(workflow, cantilever):
    models, identity, project, created, source, draft, result = publish_first(workflow, cantilever)
    other = models.create(identity, project, "Different model", 2)
    with pytest.raises(BackendError) as failure:
        models.create_branch(
            identity, project, other.model.model_id, "Wrong base", result.revision.revision_id
        )
    assert failure.value.code == "RESOURCE_NOT_FOUND"
    spatial = models.create(identity, project, "Wrong dimension", 3)
    source_draft = models.save_draft(
        identity, project, spatial.branch.branch_id, source, "canonical-si/1", None
    )
    with pytest.raises(BackendError) as failure:
        models.publish(
            identity,
            project,
            spatial.branch.branch_id,
            source_draft.draft.draft_id,
            source,
            "canonical-si/1",
            None,
            if_match=spatial.etag,
            draft_etag=source_draft.etag,
        )
    assert failure.value.code == "DIMENSION_INVALID"


@pytest.fixture
def workflow(app_engine, scopes, make_graph):
    for scope in scopes:
        make_graph(scope)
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
    return (
        ModelService(auth, work),
        ProjectService(auth, work, PostgresProjectDirectory(app_engine)),
        identities,
        scopes,
    )


def initial(workflow, cantilever):
    models, _, identities, scopes = workflow
    identity, project = identities[0], scopes[0].project_id
    created = models.create(identity, project, "Synthetic publication", 2)
    source = json.dumps(cantilever, indent=2).encode()
    draft = models.save_draft(
        identity, project, created.branch.branch_id, source, "canonical-si/1", None
    )
    return models, identity, project, created, source, draft


def publish_first(workflow, cantilever):
    models, identity, project, created, source, draft = initial(workflow, cantilever)
    result = models.publish(
        identity,
        project,
        created.branch.branch_id,
        draft.draft.draft_id,
        source,
        "canonical-si/1",
        None,
        if_match=created.etag,
        draft_etag=draft.etag,
    )
    return models, identity, project, created, source, draft, result


def test_publish_frozen_source_canonical_metadata_and_worker_read(workflow, cantilever, app_engine):
    models, identity, project, created, source, draft, result = publish_first(workflow, cantilever)
    expected = CanonicalModel.model_validate(copy.deepcopy(cantilever))
    cantilever["materials"][0]["E"] = 123.0
    detail = models.get_revision(identity, project, result.revision.revision_id)
    assert detail.source_document.encode() == source
    assert detail.canonical_model.materials[0].E == 200_000_000_000
    assert result.revision.source_hash == digest(source)
    assert result.revision.content_hash == digest(canonical_bytes(expected))
    assert result.revision.validation.content_hash == result.revision.content_hash
    assert result.revision.validation.analysis_ready is False
    assert result.revision.validation.deep_validation == "not_available"
    assert result.revision.provenance["draft_id"] == str(draft.draft.draft_id)
    assert result.branch.head_revision_id == result.revision.revision_id
    scope = workflow[3][0]
    with PostgresUnitOfWork(app_engine, scope) as uow:
        saved = uow.revisions.get(scope, result.revision.revision_id)
        assert saved.canonical_json == canonical_bytes(expected)
        assert saved.source_json == source


def test_concurrent_publish_single_head_no_orphan_and_recoverable_draft(
    workflow, cantilever, admin_engine
):
    models, identity, project, created, source, draft = initial(workflow, cantilever)
    barrier = Barrier(2)

    def publish():
        barrier.wait(timeout=10)
        try:
            return models.publish(
                identity,
                project,
                created.branch.branch_id,
                draft.draft.draft_id,
                source,
                "canonical-si/1",
                None,
                if_match=created.etag,
                draft_etag=draft.etag,
            )
        except BackendError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: publish(), range(2)))
    assert sum(isinstance(x, str) for x in results) == 1
    assert "PRECONDITION_FAILED" in results
    with admin_engine.connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(RevisionRow)
                .where(RevisionRow.model_id == created.model.model_id)
            )
            == 1
        )
    recovered = models.get_draft(identity, project, draft.draft.draft_id)
    assert recovered.draft.source_bytes == source
    assert recovered.etag == draft.etag


def test_stale_draft_etag_rejects_publish_and_preserves_new_edit(workflow, cantilever):
    models, identity, project, created, source, draft = initial(workflow, cantilever)
    modified = source + b"\n"
    edited = models.save_draft(
        identity,
        project,
        created.branch.branch_id,
        modified,
        "canonical-si/1",
        None,
        draft_id=draft.draft.draft_id,
        if_match=draft.etag,
    )
    with pytest.raises(BackendError) as failure:
        models.publish(
            identity,
            project,
            created.branch.branch_id,
            draft.draft.draft_id,
            source,
            "canonical-si/1",
            None,
            if_match=created.etag,
            draft_etag=draft.etag,
        )
    assert failure.value.code == "PRECONDITION_FAILED"
    assert models.get_draft(identity, project, draft.draft.draft_id).draft.source_bytes == modified
    assert edited.etag != draft.etag


@pytest.mark.parametrize("kind", ["branch", "payload", "base", "required"])
def test_publish_preconditions(workflow, cantilever, kind):
    models, identity, project, created, source, draft = initial(workflow, cantilever)
    tag = (
        None if kind == "required" else ("W/" + created.etag if kind == "branch" else created.etag)
    )
    with pytest.raises(BackendError) as failure:
        models.publish(
            identity,
            project,
            created.branch.branch_id,
            draft.draft.draft_id,
            source + b"\n" if kind == "payload" else source,
            "canonical-si/1",
            uuid4() if kind == "base" else None,
            if_match=tag,
            draft_etag=draft.etag,
        )
    assert failure.value.code == (
        "PRECONDITION_REQUIRED" if kind == "required" else "PRECONDITION_FAILED"
    )


def test_draft_missing_j_saves_but_cannot_publish(workflow):
    models, _, identities, scopes = workflow
    identity, project = identities[0], scopes[0].project_id
    created = models.create(identity, project, "Missing J", 3)
    source = (ROOT / "examples/source/fea3d-frame-missing-j.json").read_bytes()
    draft = models.save_draft(
        identity, project, created.branch.branch_id, source, "frontend-fea3d-v2", None
    )
    assert not draft.validation.structurally_valid
    assert any(i.code == "SECTION_PROPERTY_MISSING" for i in draft.validation.issues)
    with pytest.raises(BackendError) as failure:
        models.publish(
            identity,
            project,
            created.branch.branch_id,
            draft.draft.draft_id,
            source,
            "frontend-fea3d-v2",
            None,
            if_match=created.etag,
            draft_etag=draft.etag,
        )
    assert failure.value.code == "REVISION_INPUT_INVALID"
    assert models.get_draft(identity, project, draft.draft.draft_id).draft.source_bytes == source


def test_frontend_library_and_entity_mapping_are_frozen(workflow):
    models, _, identities, scopes = workflow
    identity, project = identities[0], scopes[0].project_id
    created = models.create(identity, project, "3D library snapshot", 3)
    library = json.loads((ROOT / "examples/source/fea3d-frame.json").read_bytes())
    frozen = copy.deepcopy(library["library"])
    source = json.dumps(library, indent=2).encode()
    draft = models.save_draft(
        identity, project, created.branch.branch_id, source, "frontend-fea3d-v2", None
    )
    result = models.publish(
        identity,
        project,
        created.branch.branch_id,
        draft.draft.draft_id,
        source,
        "frontend-fea3d-v2",
        None,
        if_match=created.etag,
        draft_etag=draft.etag,
    )
    library["library"].clear()
    detail = models.get_revision(identity, project, result.revision.revision_id)
    assert detail.library_snapshot == frozen
    assert result.revision.mapping
    assert result.revision.provenance["importer_version"] == "frontend-fea3d-v2/1"


def test_history_candidates_compare_and_explicit_head_cas(workflow, cantilever):
    models, identity, project, created, source, draft, first = publish_first(workflow, cantilever)
    source2 = source + b"\n"
    updated = models.save_draft(
        identity,
        project,
        created.branch.branch_id,
        source2,
        "canonical-si/1",
        first.revision.revision_id,
        draft_id=draft.draft.draft_id,
        if_match=draft.etag,
    )
    second = models.publish(
        identity,
        project,
        created.branch.branch_id,
        updated.draft.draft_id,
        source2,
        "canonical-si/1",
        first.revision.revision_id,
        if_match=first.etag,
        draft_etag=updated.etag,
    )
    page = models.history(identity, project, created.model.model_id, 1)
    assert [x.revision_id for x in page.items] == [second.revision.revision_id]
    assert page.next_cursor == second.revision.revision_id
    last = models.history(identity, project, created.model.model_id, 1, page.next_cursor)
    assert [x.revision_id for x in last.items] == [first.revision.revision_id]
    assert last.next_cursor is None
    comparison = models.compare(
        identity, project, first.revision.revision_id, second.revision.revision_id
    )
    assert comparison.same_content and not comparison.same_source
    candidate = models.create_branch(
        identity, project, created.model.model_id, "candidate", first.revision.revision_id
    )
    moved = models.update_head(
        identity,
        project,
        candidate.branch_id,
        second.revision.revision_id,
        first.revision.revision_id,
        etag("branch", candidate.branch_id, candidate.version),
    )
    assert moved.head_revision_id == second.revision.revision_id
    assert len(models.branches(identity, project, created.model.model_id)) == 2


@pytest.mark.parametrize("foreign", [1, 2])
def test_other_project_and_tenant_cannot_use_child_ids(workflow, cantilever, foreign):
    models, identity, project, created, source, draft, result = publish_first(workflow, cantilever)
    stranger, target = workflow[2][foreign], workflow[3][foreign].project_id
    operations = [
        lambda: models.get_revision(stranger, target, result.revision.revision_id),
        lambda: models.compare(
            stranger, target, result.revision.revision_id, result.revision.revision_id
        ),
        lambda: models.get(stranger, target, created.model.model_id),
        lambda: models.get_draft(stranger, target, draft.draft.draft_id),
        lambda: models.create_branch(
            stranger, target, created.model.model_id, "forbidden", result.revision.revision_id
        ),
        lambda: models.publish(
            stranger,
            target,
            created.branch.branch_id,
            draft.draft.draft_id,
            source,
            "canonical-si/1",
            None,
            if_match=created.etag,
            draft_etag=draft.etag,
        ),
    ]
    for operation in operations:
        with pytest.raises(BackendError) as failure:
            operation()
        assert failure.value.code == "RESOURCE_NOT_FOUND"
    if foreign == 2:
        with pytest.raises(BackendError) as failure:
            models.get_revision(stranger, project, result.revision.revision_id)
        assert failure.value.code == "RESOURCE_NOT_FOUND"


@pytest.mark.parametrize("resource", ["model", "project"])
def test_logical_delete_hides_children_but_retains_revision(
    workflow, cantilever, admin_engine, app_engine, resource
):
    models, identity, project, created, source, draft, result = publish_first(workflow, cantilever)
    if resource == "model":
        models.delete(identity, project, created.model.model_id)
    else:
        workflow[1].delete(identity, project)
    with pytest.raises(BackendError) as failure:
        models.get_revision(identity, project, result.revision.revision_id)
    assert failure.value.code == "RESOURCE_NOT_FOUND"
    with admin_engine.connect() as conn:
        row = conn.scalar(
            select(RevisionRow.source_bytes).where(RevisionRow.id == result.revision.revision_id)
        )
        assert row == source
        table = ModelRow if resource == "model" else ProjectRow
        key = created.model.model_id if resource == "model" else project
        assert conn.scalar(select(table.deleted_at).where(table.id == key)) is not None
    with PostgresUnitOfWork(app_engine, workflow[3][0]) as uow:
        with pytest.raises(BackendError):
            uow.revisions.get(workflow[3][0], result.revision.revision_id)


def test_project_lifecycle_existing_id_and_tenant_isolation(workflow):
    _, projects, identities, scopes = workflow
    identity, tenant = identities[0], scopes[0].tenant_id
    project_id = uuid4()
    created = projects.create(identity, tenant, "Existing imported ID", project_id)
    assert created.project_id == project_id
    assert projects.rename(identity, project_id, "Renamed").name == "Renamed"
    assert projects.get(identity, project_id).name == "Renamed"
    page = projects.list(identity, tenant, 1)
    assert len(page.items) == 1 and page.next_offset == 1
    assert all(p.tenant_id == tenant for p in projects.list(identity, tenant).items)
    assert projects.list(identities[2], tenant).items == ()
    with pytest.raises(BackendError) as failure:
        projects.create(identities[2], tenant, "Wrong tenant")
    assert failure.value.code == "ACTION_FORBIDDEN"
    with pytest.raises(BackendError) as failure:
        projects.create(identity, tenant, "Duplicate ID", project_id)
    assert failure.value.code == "RESOURCE_CONFLICT"


def test_commit_failure_rolls_back_revision_head_and_keeps_draft(
    workflow, cantilever, app_engine, admin_engine
):
    models, identity, project, created, source, draft = initial(workflow, cantilever)

    class FailedCommit(PostgresUnitOfWork):
        def commit(self):
            raise RuntimeError("injected commit failure")

    failing = ModelService(models.authorization, lambda scope: FailedCommit(app_engine, scope))
    with pytest.raises(RuntimeError, match="injected"):
        failing.publish(
            identity,
            project,
            created.branch.branch_id,
            draft.draft.draft_id,
            source,
            "canonical-si/1",
            None,
            if_match=created.etag,
            draft_etag=draft.etag,
        )
    with admin_engine.connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(RevisionRow)
                .where(RevisionRow.model_id == created.model.model_id)
            )
            == 0
        )
    assert models.branches(identity, project, created.model.model_id)[0].head_revision_id is None
    assert models.get_draft(identity, project, draft.draft.draft_id).draft.source_bytes == source


def test_deep_validator_port_freezes_errors_without_claiming_analysis(workflow, cantilever):
    models, identity, project, created, source, draft = initial(workflow, cantilever)

    class ExplicitTestValidator:
        version = "test-only-validator/1"

        def validate(self, model):
            return (
                Issue(
                    code="TEST_ONLY_GEOMETRY_DIAGNOSIS",
                    message="Synthetic diagnostic",
                    stage="geometry",
                ),
            )

    with_port = ModelService(models.authorization, models.work, ExplicitTestValidator())
    result = with_port.publish(
        identity,
        project,
        created.branch.branch_id,
        draft.draft.draft_id,
        source,
        "canonical-si/1",
        None,
        if_match=created.etag,
        draft_etag=draft.etag,
    )
    assert result.revision.validation.deep_validation == "checked"
    assert result.revision.validation.analysis_ready is False
    assert any(i.code == "TEST_ONLY_GEOMETRY_DIAGNOSIS" for i in result.revision.validation.issues)


def test_real_authenticated_http_project_to_publish_conflict_and_read(
    app_url, admin_engine, scopes, cantilever
):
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
                scopes=sorted(ACTIONS),
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
    app = create_app(Settings(database_url=app_url))
    with TestClient(app, base_url="http://127.0.0.1") as http:
        headers = {"Authorization": "Bearer " + token, "Origin": "http://localhost:5173"}
        response = http.post(
            "/api/v1/projects",
            json={"tenant_id": str(scope.tenant_id), "name": "HTTP"},
            headers=headers,
        )
        assert response.status_code == 201, response.text
        prefix = "/api/v1/projects/" + response.json()["project_id"]
        response = http.post(
            prefix + "/models", json={"name": "HTTP model", "dimension": 2}, headers=headers
        )
        assert response.status_code == 201, response.text
        branch = response.json()["branch"]["branch_id"]
        branch_tag = response.headers["etag"]
        endpoint = prefix + "/branches/" + branch
        source = json.dumps(cantilever, indent=2)
        payload = {
            "source_document": source,
            "source_profile": "canonical-si/1",
            "base_revision_id": None,
        }
        response = http.post(endpoint + "/drafts", json=payload, headers=headers)
        assert response.status_code == 201, response.text
        draft = response.json()["draft"]["draft_id"]
        draft_tag = response.headers["etag"]
        publish = {**payload, "draft_id": draft, "draft_etag": draft_tag}
        assert http.post(endpoint + "/revisions", json=publish, headers=headers).status_code == 428
        response = http.post(
            endpoint + "/revisions", json=publish, headers={**headers, "If-Match": branch_tag}
        )
        assert response.status_code == 201, response.text
        assert "ETag" in response.headers["access-control-expose-headers"]
        revision = response.json()["revision"]["revision_id"]
        assert (
            http.post(
                endpoint + "/revisions", json=publish, headers={**headers, "If-Match": branch_tag}
            ).status_code
            == 412
        )
        recovered = http.get(prefix + "/drafts/" + draft, headers=headers)
        assert recovered.status_code == 200
        assert recovered.json()["draft"]["source_bytes"] == source
        assert (
            http.get(prefix + "/revisions/" + revision, headers=headers).json()["source_document"]
            == source
        )
        assert http.get(prefix + "/revisions/" + revision).status_code == 401
