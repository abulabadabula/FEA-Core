"""Actual 0010 database/archive -> isolated additive 0011 restore -> typed proposal apply."""

import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from fea_backend.api.app import create_app
from fea_backend.config import Settings
from fea_backend.domain.contracts import ProjectScope
from fea_backend.domain.models import CanonicalModel
from fea_backend.infrastructure.backup.common import checksum
from fea_backend.infrastructure.backup.restore import restore
from fea_backend.infrastructure.backup.snapshot import backup, inspect_backup
from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.infrastructure.db.mappings import CredentialRow
from fea_backend.infrastructure.db.migrate import upgrade
from fea_backend.infrastructure.db.repositories import (
    PostgresBranchRepository,
    PostgresModelRepository,
    PostgresProjectRepository,
    PostgresRevisionRepository,
)
from fea_backend.infrastructure.identity.admin import IdentityAdministrator
from tests.integration.db.test_recovery import PG_BIN, empty_database

pytestmark = [
    pytest.mark.postgres,
    pytest.mark.windows_process,
    pytest.mark.usefixtures("queue_engine"),
]


@pytest.mark.parametrize("source_schema", ["0010_lifecycle", "0011_model_proposals"])
def test_legacy_0010_backup_upgrades_only_isolated_target_and_accepts_proposals(
    admin_url, cantilever, tmp_path, source_schema
):
    with empty_database(admin_url) as source_url, empty_database(admin_url) as target_url:
        operator = make_engine(source_url)
        try:
            upgrade(operator, source_schema)
            issued = IdentityAdministrator(operator).bootstrap_local()
            scope = ProjectScope(
                tenant_id=issued.tenant_id, project_id=uuid4(), principal_id=issued.principal_id
            )
            model = CanonicalModel.model_validate(cantilever)
            source_bytes = json.dumps(cantilever, indent=2).encode()
            with operator.begin() as conn, Session(bind=conn) as session:
                # Operator seed uses actual production repositories and real immutable bytes.
                PostgresProjectRepository(session, scope).create("Legacy source")
                stored = PostgresModelRepository(session, scope).create("Legacy beam", 2)
                branch = PostgresBranchRepository(session, scope).create(stored.model_id, "main")
                revision = PostgresRevisionRepository(session, scope).add(
                    stored.model_id,
                    branch.branch_id,
                    source_bytes,
                    model,
                    source_profile="canonical-si/1",
                )
                branch = PostgresBranchRepository(session, scope).compare_and_set_head(
                    branch.branch_id, 0, None, revision.revision_id
                )
            settings = Settings(data_dir=tmp_path / "source/data", solver_allowlist=("native-2d",))
            backup(operator, source_url, settings, tmp_path / "backup", PG_BIN)
            manifest = inspect_backup(tmp_path / "backup")
            assert manifest.schema_revision == source_schema
            original_dump = checksum(tmp_path / "backup/database.dump")
            restore(
                target_url, tmp_path / "backup", tmp_path / "restored", issued.credential_id, PG_BIN
            )
            restored = Settings(_env_file=tmp_path / "restored/.env")
            credential = json.loads((tmp_path / "restored/credential.json").read_text())
            headers = {"Authorization": "Bearer " + credential["token"]}
            with TestClient(create_app(restored), base_url="http://127.0.0.1") as client:
                prefix = f"/api/v1/projects/{scope.project_id}"
                assert (
                    client.get(
                        "/api/v1/auth/me", headers={"Authorization": "Bearer " + issued.token}
                    ).status_code
                    == 401
                )
                original = client.get(
                    prefix + f"/revisions/{revision.revision_id}", headers=headers
                )
                assert original.status_code == 200, original.text
                assert original.json()["metadata"]["content_hash"] == revision.content_hash
                assert original.json()["source_document"].encode() == source_bytes
                expected = f'"branch:{branch.branch_id}:{branch.version}"'
                request = {
                    "base_revision_id": str(revision.revision_id),
                    "expected_head_etag": expected,
                    "commands": [
                        {
                            "op": "MoveNode",
                            "node_id": "node:2",
                            "expected_coordinates": [3.0, 0.0, 0.0],
                            "coordinates": [4.0, 0.0, 0.0],
                        }
                    ],
                }
                proposed = client.post(
                    prefix + f"/branches/{branch.branch_id}/model-proposals",
                    headers=headers,
                    json=request,
                )
                assert proposed.status_code == 201, proposed.text
                applied = client.post(
                    prefix + f"/model-proposals/{proposed.json()['proposal_id']}/apply",
                    headers={
                        **headers,
                        "If-Match": expected,
                        "Idempotency-Key": "legacy-target-apply",
                    },
                )
                assert applied.status_code == 200, applied.text
            target = make_engine(target_url)
            try:
                with target.connect() as conn:
                    assert (
                        conn.scalar(text("SELECT version_num FROM fea.alembic_version"))
                        == "0012_result_exports"
                    )
            finally:
                target.dispose()
            with operator.connect() as conn:
                assert (
                    conn.scalar(text("SELECT version_num FROM fea.alembic_version"))
                    == source_schema
                )
                assert (
                    conn.scalar(
                        select(CredentialRow.revoked_at).where(
                            CredentialRow.id == issued.credential_id
                        )
                    )
                    is None
                )
            assert checksum(tmp_path / "backup/database.dump") == original_dump
            (tmp_path / "legacy-proposal-recovery.json").write_text(
                json.dumps(
                    {
                        "source_schema": source_schema,
                        "target_schema": "0012_result_exports",
                        "source_and_archive_unchanged": True,
                        "preserved_source_hash": revision.source_hash,
                        "old_token_rejected": True,
                        "proposal_applied": True,
                    }
                ),
                encoding="utf-8",
            )
        finally:
            operator.dispose()
