import json
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from psycopg import sql
from sqlalchemy import insert, select, text
from sqlalchemy.engine import make_url

from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import canonical_bytes, digest
from fea_backend.infrastructure.backup.common import HEAD
from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.infrastructure.db.mappings import BranchRow, DraftRow, ModelRow, RevisionRow
from fea_backend.infrastructure.db.migrate import migration_config, upgrade

pytestmark = pytest.mark.postgres


def test_empty_database_upgrade_is_idempotent_and_metadata_matches(admin_engine):
    upgrade(admin_engine)
    with admin_engine.begin() as conn:
        assert conn.scalar(text("SELECT version_num FROM fea.alembic_version")) == HEAD
        config = migration_config()
        config.attributes["connection"] = conn
        command.check(config)


def test_previous_schema_upgrade_preserves_ids_content_and_public_projects(admin_url, cantilever):
    # An independent database, not the migrated DB shared by repository tests.
    name = "fea_test_upgrade_" + uuid4().hex
    root_url = make_url(admin_url).set(database="postgres").render_as_string(hide_password=False)
    with psycopg.connect(root_url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    engine = make_engine(
        make_url(admin_url).set(database=name).render_as_string(hide_password=False)
    )
    principal, tenant, project = uuid4(), uuid4(), uuid4()
    try:
        upgrade(engine, "0001_identity_projects")
        with engine.begin() as conn:
            conn.execute(
                text("INSERT INTO fea.users(id,external_subject) VALUES (:u,:s)"),
                {"u": principal, "s": "synthetic:" + str(principal)},
            )
            conn.execute(
                text("INSERT INTO fea.tenants(id,name) VALUES (:t,'Existing tenant')"),
                {"t": tenant},
            )
            conn.execute(
                text("INSERT INTO fea.memberships(tenant_id,user_id,role) VALUES (:t,:u,'owner')"),
                {"t": tenant, "u": principal},
            )
            conn.execute(
                text(
                    "INSERT INTO fea.projects(id,tenant_id,name,created_by) "
                    "VALUES (:p,:t,'Existing project',:u)"
                ),
                {"p": project, "t": tenant, "u": principal},
            )
            conn.execute(text("CREATE TABLE public.projects(id uuid PRIMARY KEY, content text)"))
            conn.execute(
                text("INSERT INTO public.projects VALUES (:p,'Preserve Supabase-shaped source')"),
                {"p": project},
            )
        upgrade(engine, "0003_identity_authorization")
        model, branch, revision, draft = [uuid4() for _ in range(4)]
        source = json.dumps(cantilever, indent=2).encode()
        frozen = canonical_bytes(CanonicalModel.model_validate(cantilever))
        with engine.begin() as conn:
            conn.execute(
                insert(ModelRow).values(
                    id=model,
                    tenant_id=tenant,
                    project_id=project,
                    name="Existing model",
                    dimension=2,
                )
            )
            conn.execute(
                insert(BranchRow).values(
                    id=branch, model_id=model, tenant_id=tenant, project_id=project, name="main"
                )
            )
            conn.execute(
                insert(RevisionRow).values(
                    id=revision,
                    tenant_id=tenant,
                    project_id=project,
                    model_id=model,
                    branch_id=branch,
                    dimension=2,
                    created_by=principal,
                    source_profile="canonical-si/1",
                    schema_version="fea-model/1.0",
                    canonicalizer_version="fea-canonical-json/1",
                    source_hash=digest(source),
                    content_hash=digest(frozen),
                    source_json=cantilever,
                    canonical_json=json.loads(frozen)["model"],
                    library_snapshot={},
                    source_bytes=source,
                    canonical_bytes=frozen,
                )
            )
            conn.execute(
                insert(DraftRow).values(
                    id=draft,
                    tenant_id=tenant,
                    project_id=project,
                    model_id=model,
                    branch_id=branch,
                    source_json=cantilever,
                )
            )
        upgrade(engine)
        with engine.connect() as conn:
            row = conn.execute(text("SELECT id,tenant_id,name,created_by FROM fea.projects")).one()
            assert tuple(row) == (project, tenant, "Existing project", principal)
            assert conn.execute(text("SELECT id,content FROM public.projects")).one() == (
                project,
                "Preserve Supabase-shaped source",
            )
            assert (
                conn.scalar(select(RevisionRow.source_bytes).where(RevisionRow.id == revision))
                == source
            )
            assert (
                conn.scalar(select(RevisionRow.canonical_bytes).where(RevisionRow.id == revision))
                == frozen
            )
            assert (
                conn.scalar(
                    select(RevisionRow.publication_metadata).where(RevisionRow.id == revision)
                )
                == {}
            )
            assert conn.execute(
                select(DraftRow.source_profile, DraftRow.source_bytes).where(DraftRow.id == draft)
            ).one() == (None, None)
        # A downgrade must refuse data loss rather than pretending rollback is safe.
        with pytest.raises(RuntimeError, match="FORWARD_REPAIR_REQUIRED"):
            with engine.begin() as conn:
                config = migration_config()
                config.attributes["connection"] = conn
                command.downgrade(config, "0001_identity_projects")
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT count(*) FROM fea.projects")) == 1
    finally:
        engine.dispose()
        with psycopg.connect(root_url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
