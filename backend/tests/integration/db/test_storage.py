import copy
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url

from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import canonical_bytes, content_hash, digest
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.infrastructure.db.mappings import ProjectRow, RevisionRow
from fea_backend.infrastructure.db.uow import PostgresUnitOfWork
from fea_backend.preprocessing.importers import import_document

pytestmark = pytest.mark.postgres


def add_revision(uow, model, branch, cantilever, **options):
    source = json.dumps(cantilever, indent=2).encode()
    return uow.revisions.add(
        model.model_id,
        branch.branch_id,
        source,
        CanonicalModel.model_validate(cantilever),
        source_profile="canonical-si/1",
        **options,
    )


def test_project_crud_and_explicit_commit(app_engine, scopes):
    scope = scopes[0]
    with PostgresUnitOfWork(app_engine, scope) as uow:
        created = uow.projects.create("Project 1")
        assert created.project_id == scope.project_id
        assert uow.projects.get().created_by == scope.principal_id
        uow.projects.rename("Renamed")
        uow.commit()
    with PostgresUnitOfWork(app_engine, scope) as uow:
        assert uow.projects.get().name == "Renamed"
        uow.projects.delete()
        uow.commit()
    with pytest.raises(BackendError, match="unavailable"):
        with PostgresUnitOfWork(app_engine, scope) as uow:
            uow.projects.get()


def test_no_commit_rolls_back_and_exception_rolls_back(app_engine, scopes):
    with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
        uow.projects.create("Not committed")
    with pytest.raises(BackendError):
        with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
            uow.projects.get()
    with pytest.raises(RuntimeError, match="injected failure"):
        with PostgresUnitOfWork(app_engine, scopes[1]) as uow:
            uow.projects.create("Rolled back")
            raise RuntimeError("injected failure")
    with pytest.raises(BackendError):
        with PostgresUnitOfWork(app_engine, scopes[1]) as uow:
            uow.projects.get()


def test_rollback_is_atomic_after_constraint_failure(app_engine, scopes):
    with pytest.raises(BackendError) as failure:
        with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
            uow.projects.create("Should not survive")
            uow.branches.create(uuid4(), "Invalid model reference")
            uow.commit()
    # M06 parent-live RLS rejects an invisible/missing model before the FK check.
    assert failure.value.code == "DB_ACCESS_DENIED"
    assert "INSERT" not in str(failure.value)
    with pytest.raises(BackendError):
        with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
            uow.projects.get()


def test_revision_roundtrip_freezes_bytes_and_metadata(app_engine, scopes, make_graph, cantilever):
    _, model, branch = make_graph(scopes[0])
    original = copy.deepcopy(cantilever)
    with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
        saved = add_revision(uow, model, branch, cantilever)
        uow.commit()
    cantilever["materials"][0]["E"] = 999
    with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
        loaded = uow.revisions.get(scopes[0], saved.revision_id)
        assert loaded.source_json == json.dumps(original, indent=2).encode()
        expected = CanonicalModel.model_validate(original)
        assert loaded.canonical_json == canonical_bytes(expected)
        assert loaded.content_hash == content_hash(expected)
        assert loaded.source_hash == digest(loaded.source_json)


def test_draft_cas_and_detached_json(app_engine, scopes, make_graph):
    _, model, branch = make_graph(scopes[0])
    value = {"version": 1, "metadata": {"name": "Draft"}}
    with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
        draft = uow.drafts.create(model.model_id, branch.branch_id, value)
        value["metadata"]["name"] = "Mutated caller"
        draft.source_json["metadata"]["name"] = "Mutated returned DTO"
        assert uow.drafts.get(draft.draft_id).source_json["metadata"]["name"] == "Draft"
        updated = uow.drafts.replace(draft.draft_id, 0, {"version": 1, "nodes": []})
        assert updated.version == 1
        uow.commit()
    with pytest.raises(BackendError) as failure:
        with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
            uow.drafts.replace(draft.draft_id, 0, {})
    assert failure.value.code == "PRECONDITION_FAILED"


@pytest.mark.parametrize("other_index", [1, 2])
def test_foreign_project_and_tenant_references_rejected(
    app_engine,
    scopes,
    make_graph,
    other_index,
):
    make_graph(scopes[0])
    _, foreign_model, _ = make_graph(scopes[other_index])
    with pytest.raises(BackendError) as failure:
        with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
            uow.branches.create(foreign_model.model_id, "Cross scope")
            uow.commit()
    assert failure.value.code == "DB_ACCESS_DENIED"


def test_head_cannot_reference_revision_of_different_model(
    app_engine,
    scopes,
    make_graph,
    cantilever,
):
    _, model, branch = make_graph(scopes[0])
    with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
        other_model = uow.models.create("Other model", 2)
        other_branch = uow.branches.create(other_model.model_id, "main")
        foreign = add_revision(uow, other_model, other_branch, cantilever)
        uow.commit()
    with pytest.raises(BackendError) as failure:
        with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
            uow.branches.compare_and_set_head(branch.branch_id, 0, None, foreign.revision_id)
            uow.commit()
    assert failure.value.code == "DB_REFERENCE_INVALID"


def test_revision_base_cannot_reference_other_project(app_engine, scopes, make_graph, cantilever):
    _, model, branch = make_graph(scopes[0])
    _, other_model, other_branch = make_graph(scopes[1])
    with PostgresUnitOfWork(app_engine, scopes[1]) as uow:
        foreign = add_revision(uow, other_model, other_branch, cantilever)
        uow.commit()
    with pytest.raises(BackendError) as failure:
        with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
            add_revision(uow, model, branch, cantilever, base_revision_id=foreign.revision_id)
            uow.commit()
    assert failure.value.code == "DB_REFERENCE_INVALID"


def test_revision_dimension_is_checked_by_database(app_engine, scopes, make_graph, cantilever):
    make_graph(scopes[0])
    with pytest.raises(BackendError) as failure:
        with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
            spatial = uow.models.create("3D", 3)
            branch = uow.branches.create(spatial.model_id, "main")
            add_revision(uow, spatial, branch, cantilever)
            uow.commit()
    assert failure.value.code == "DB_REFERENCE_INVALID"


def test_app_privileges_prevent_revision_update_and_delete(
    app_engine,
    scopes,
    make_graph,
    cantilever,
):
    _, model, branch = make_graph(scopes[0])
    with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
        revision = add_revision(uow, model, branch, cantilever)
        uow.commit()
    for command in (
        "UPDATE fea.model_revisions SET source_profile = :value WHERE id = :id",
        "DELETE FROM fea.model_revisions WHERE id = :id",
    ):
        with pytest.raises(BackendError) as failure:
            with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
                uow.revisions.session.execute(
                    text(command), {"id": revision.revision_id, "value": "altered"}
                )
                uow.commit()
        assert failure.value.code == "DB_ACCESS_DENIED"


def test_trigger_prevents_mutation_even_if_update_is_accidentally_granted(
    app_engine,
    app_url,
    admin_url,
    scopes,
    make_graph,
    cantilever,
):
    _, model, branch = make_graph(scopes[0])
    with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
        revision = add_revision(uow, model, branch, cantilever)
        uow.commit()
    role = make_url(app_url).username
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(
            sql.SQL("GRANT UPDATE, DELETE ON fea.model_revisions TO {}").format(
                sql.Identifier(role)
            )
        )
    try:
        for command in (
            "UPDATE fea.model_revisions SET source_profile = :value WHERE id = :id",
            "DELETE FROM fea.model_revisions WHERE id = :id",
        ):
            with pytest.raises(BackendError) as failure:
                with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
                    uow.revisions.session.execute(
                        text(command), {"id": revision.revision_id, "value": "altered"}
                    )
                    uow.commit()
            assert failure.value.code == "IMMUTABLE_REVISION"
    finally:
        with psycopg.connect(admin_url, autocommit=True) as conn:
            conn.execute(
                sql.SQL("REVOKE UPDATE, DELETE ON fea.model_revisions FROM {}").format(
                    sql.Identifier(role)
                )
            )


def test_concurrent_head_cas_has_one_winner_and_no_orphan_revision(
    app_engine,
    admin_engine,
    scopes,
    make_graph,
    cantilever,
):
    _, model, branch = make_graph(scopes[0])
    barrier = Barrier(2)

    def attempt(index):
        modified = copy.deepcopy(cantilever)
        modified["metadata"]["candidate"] = index
        try:
            with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
                current = uow.branches.get(branch.branch_id)
                revision = add_revision(uow, model, branch, modified)
                barrier.wait(timeout=10)
                uow.branches.compare_and_set_head(
                    branch.branch_id,
                    current.version,
                    current.head_revision_id,
                    revision.revision_id,
                )
                uow.commit()
                return "won"
        except BackendError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(attempt, (1, 2)))
    assert sorted(results) == ["PRECONDITION_FAILED", "won"]
    with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
        assert uow.branches.get(branch.branch_id).version == 1
    with admin_engine.connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(RevisionRow)
                .where(RevisionRow.model_id == model.model_id)
            )
            == 1
        )


def test_head_cas_checks_expected_head_as_well_as_version(
    app_engine, scopes, make_graph, cantilever
):
    _, model, branch = make_graph(scopes[0])
    with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
        revision = add_revision(uow, model, branch, cantilever)
        uow.commit()
    with pytest.raises(BackendError) as failure:
        with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
            uow.branches.compare_and_set_head(branch.branch_id, 0, uuid4(), revision.revision_id)
    assert failure.value.code == "PRECONDITION_FAILED"


def test_pool_reuse_drops_context_after_commit_and_rollback(app_url, scopes):
    engine = make_engine(app_url, pool_size=1, max_overflow=0)
    try:
        with engine.connect() as conn:
            pid = conn.scalar(text("SELECT pg_backend_pid()"))
        for index, scope in enumerate(scopes):
            with PostgresUnitOfWork(engine, scope) as uow:
                uow.projects.create("Scoped project")
                if index % 2 == 0:
                    uow.commit()
            with engine.connect() as conn:
                assert conn.scalar(text("SELECT pg_backend_pid()")) == pid
                for setting in ("tenant_id", "principal_id", "project_id"):
                    assert (
                        conn.scalar(
                            text(f"SELECT nullif(current_setting('fea.{setting}', true), '')")
                        )
                        is None
                    )
                assert conn.scalar(select(func.count()).select_from(ProjectRow)) == 0
    finally:
        engine.dispose()


def test_no_context_fails_closed_on_every_table(app_engine, scopes, make_graph):
    make_graph(scopes[0])
    with app_engine.connect() as conn:
        for table in (
            "users",
            "tenants",
            "memberships",
            "projects",
            "project_memberships",
            "models",
            "model_branches",
            "model_drafts",
            "model_revisions",
        ):
            assert conn.scalar(text(f"SELECT count(*) FROM fea.{table}")) == 0


def test_cross_scope_reads_and_forged_scope_fail(app_engine, scopes, make_graph, cantilever):
    _, model, branch = make_graph(scopes[0])
    make_graph(scopes[1])
    make_graph(scopes[2])
    with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
        revision = add_revision(uow, model, branch, cantilever)
        uow.commit()
    for scope in scopes[1:]:
        with pytest.raises(BackendError) as failure:
            with PostgresUnitOfWork(app_engine, scope) as uow:
                uow.revisions.get(scope, revision.revision_id)
        assert failure.value.code == "RESOURCE_NOT_FOUND"
    forged = scopes[2].model_copy(update={"principal_id": scopes[0].principal_id})
    with pytest.raises(BackendError) as failure:
        with PostgresUnitOfWork(app_engine, forged):
            pytest.fail("Forged tenant membership accepted")
    assert failure.value.code == "PROJECT_ACCESS_DENIED"


def test_caller_cannot_change_repository_scope(app_engine, scopes, make_graph, cantilever):
    _, model, branch = make_graph(scopes[0])
    with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
        revision = add_revision(uow, model, branch, cantilever)
        with pytest.raises(BackendError) as failure:
            uow.revisions.get(scopes[1], revision.revision_id)
        assert failure.value.code == "SCOPE_MISMATCH"


def test_superuser_is_rejected_as_application_connection(admin_engine, scopes):
    with pytest.raises(BackendError) as failure:
        with PostgresUnitOfWork(admin_engine, scopes[0]):
            pytest.fail("Unsafe application role accepted")
    assert failure.value.code == "UNSAFE_DATABASE_ROLE"


def test_all_tables_force_rls_and_app_is_unprivileged(admin_engine, app_engine):
    with admin_engine.connect() as conn:
        flags = conn.execute(
            text("""
            SELECT relrowsecurity, relforcerowsecurity FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'fea' AND c.relkind='r'
            AND c.relname NOT IN ('alembic_version','auth_credentials','identity_bindings')
        """)
        ).all()
        assert len(flags) == 23  # M19 adds immutable proposals and application receipts.
        assert all(row[0] and row[1] for row in flags)
    with app_engine.connect() as conn:
        role = conn.execute(
            text(
                "SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole "
                "FROM pg_roles WHERE rolname=current_user"
            )
        ).one()
        assert not any(role)


def test_revision_hash_constraint_rejects_tampered_bytes(
    app_engine,
    scopes,
    make_graph,
    cantilever,
):
    _, model, branch = make_graph(scopes[0])
    with pytest.raises(BackendError) as failure:
        with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
            saved = add_revision(uow, model, branch, cantilever)
            row = uow.revisions.session.get(RevisionRow, saved.revision_id)
            bad = {
                column.name: getattr(row, column.name) for column in RevisionRow.__table__.columns
            }
            bad["id"] = uuid4()
            bad["source_bytes"] = b'{"tampered":true}'
            uow.revisions.session.execute(RevisionRow.__table__.insert().values(**bad))
            uow.commit()
    assert failure.value.code == "DB_CONSTRAINT_VIOLATION"


def test_transaction_closes_after_commit(app_engine, scopes):
    with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
        uow.projects.create("Commit once")
        uow.commit()
        with pytest.raises(BackendError) as failure:
            uow.projects.get()
        assert failure.value.code == "TRANSACTION_CLOSED"


def test_unordered_entities_have_a_consistent_canonical_jsonb_projection(
    app_engine,
    scopes,
    make_graph,
    cantilever,
):
    _, model, branch = make_graph(scopes[0])
    original_hash = content_hash(CanonicalModel.model_validate(cantilever))
    cantilever["nodes"].reverse()
    with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
        saved = add_revision(uow, model, branch, cantilever)
        uow.commit()
    with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
        loaded = uow.revisions.get(scopes[0], saved.revision_id)
        assert loaded.content_hash == original_hash
        assert json.loads(loaded.canonical_json)["model"]["nodes"][0]["id"] == "node:1"
        assert json.loads(loaded.source_json)["nodes"][0]["id"] == "node:2"


def test_lock_timeout_is_diagnostic_and_failed_transaction_rolls_back(
    app_engine,
    scopes,
    make_graph,
):
    make_graph(scopes[0])
    with PostgresUnitOfWork(app_engine, scopes[0]) as first:
        first.projects.rename("Winner holds lock")
        with pytest.raises(BackendError) as failure:
            with PostgresUnitOfWork(app_engine, scopes[0]) as second:
                second.projects.session.execute(text("SET LOCAL lock_timeout = '100ms'"))
                second.projects.rename("Blocked loser")
                second.commit()
        assert failure.value.code == "DB_TIMEOUT"
        first.commit()
    with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
        assert uow.projects.get().name == "Winner holds lock"


@pytest.mark.parametrize("tampering", ["missing_model", "missing_version", "library"])
def test_revision_envelope_and_library_cannot_bypass_checks_with_null(
    app_engine,
    scopes,
    make_graph,
    cantilever,
    tampering,
):
    _, model, branch = make_graph(scopes[0])
    with pytest.raises(BackendError) as failure:
        with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
            saved = add_revision(uow, model, branch, cantilever)
            row = uow.revisions.session.get(RevisionRow, saved.revision_id)
            bad = {
                column.name: getattr(row, column.name) for column in RevisionRow.__table__.columns
            }
            bad["id"] = uuid4()
            if tampering == "library":
                bad["library_snapshot"] = {"invented": True}
            else:
                payload = json.loads(bad["canonical_bytes"])
                del payload["model" if tampering == "missing_model" else "canonicalizer"]
                bad["canonical_bytes"] = json.dumps(payload).encode()
                bad["content_hash"] = digest(bad["canonical_bytes"])
            uow.revisions.session.execute(RevisionRow.__table__.insert().values(**bad))
            uow.commit()
    assert failure.value.code == "DB_CONSTRAINT_VIOLATION"


def test_source_library_and_old_revision_stay_frozen(
    app_engine,
    admin_engine,
    scopes,
):
    path = Path(__file__).resolve().parents[3] / "examples/source/fea3d-frame.json"
    source = path.read_bytes()
    first = import_document(source, "frontend-fea3d-v2")
    assert first.canonical_model is not None
    with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
        uow.projects.create("3D project")
        model = uow.models.create("3D frame", 3)
        branch = uow.branches.create(model.model_id, "main")
        old = uow.revisions.add(
            model.model_id,
            branch.branch_id,
            source,
            first.canonical_model,
            source_profile="frontend-fea3d-v2/1",
        )
        uow.commit()
    modified = json.loads(source)
    modified["library"]["materials"][0]["youngsModulus"] = 300000
    modified_bytes = json.dumps(modified).encode()
    second = import_document(modified_bytes, "frontend-fea3d-v2")
    with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
        new = uow.revisions.add(
            model.model_id,
            branch.branch_id,
            modified_bytes,
            second.canonical_model,
            source_profile="frontend-fea3d-v2/1",
            base_revision_id=old.revision_id,
        )
        uow.commit()
    with PostgresUnitOfWork(app_engine, scopes[0]) as uow:
        previous = uow.revisions.get(scopes[0], old.revision_id)
        current = uow.revisions.get(scopes[0], new.revision_id)
        assert json.loads(previous.canonical_json)["model"]["materials"][0]["E"] == 200e9
        assert json.loads(current.canonical_json)["model"]["materials"][0]["E"] == 300e9
        assert previous.source_json == source
    with admin_engine.connect() as conn:
        library = conn.scalar(
            select(RevisionRow.library_snapshot).where(RevisionRow.id == old.revision_id)
        )
        assert library == json.loads(source)["library"]
