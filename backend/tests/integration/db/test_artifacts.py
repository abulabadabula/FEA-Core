"""Real PostgreSQL RLS + private local filesystem lifecycle; no fake cloud coverage."""

import io
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import numpy as np
import pytest
from sqlalchemy import select, update

from fea_backend.application.artifacts.formats import numpy_payload
from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.application.security.service import AuthorizationService
from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.local import LocalArtifactStore
from fea_backend.infrastructure.db.mappings import ArtifactRow, MembershipRow, ModelRow
from fea_backend.infrastructure.db.uow import PostgresUnitOfWork
from fea_backend.infrastructure.identity.store import PostgresIdentityStore
from tests.integration.db.test_preprocessing import pipeline as pipeline

pytestmark = pytest.mark.postgres


@pytest.fixture
def artifacts(app_engine, tmp_path, pipeline):
    store = LocalArtifactStore(tmp_path / "private")
    service = ArtifactService(
        AuthorizationService(PostgresIdentityStore(app_engine)),
        lambda scope: PostgresUnitOfWork(app_engine, scope),
        lambda: store,
    )
    return service, store


def publish_diagnostic(service, scope, artifact_id):
    # Private repository transaction for this generic diagnostic only. Result publication
    # requires the M14 job/attempt fence and quality gate, not a public storage method.
    with service.work(scope) as uow:
        uow.artifacts.transition(artifact_id, "staged", "published")
        uow.commit()


def test_real_staging_verification_publication_and_range(artifacts, pipeline):
    service, store = artifacts
    identity, scope = pipeline[2][0], pipeline[3][0]
    artifact = service.stage(identity, scope.project_id, io.BytesIO(b"private content"))
    assert artifact.state == "staged" and artifact.byte_length == 15
    assert "storage_key" not in artifact.model_dump() and "store_id" not in artifact.model_dump()
    with pytest.raises(BackendError, match="unavailable"):
        service.head(identity, scope.project_id, artifact.artifact_id)
    assert service.verify_staged(identity, scope.project_id, artifact.artifact_id) == artifact
    publish_diagnostic(service, scope, artifact.artifact_id)
    assert service.head(identity, scope.project_id, artifact.artifact_id).state == "published"
    with service.open_range(
        identity, scope.project_id, artifact.artifact_id, offset=8, length=4
    ) as (
        descriptor,
        chunks,
    ):
        assert b"".join(chunks) == b"cont" and descriptor.checksum == artifact.checksum
    assert len(list(store.root.rglob("*.bin"))) == 1


def test_real_cross_tenant_and_same_tenant_other_project_are_hidden(artifacts, pipeline):
    service, _ = artifacts
    identities, scopes = pipeline[2:4]
    artifact = service.stage(identities[0], scopes[0].project_id, io.BytesIO(b"secret"))
    publish_diagnostic(service, scopes[0], artifact.artifact_id)
    for other in (1, 2):
        with pytest.raises(BackendError) as error:
            service.head(identities[other], scopes[other].project_id, artifact.artifact_id)
        assert error.value.code == "RESOURCE_NOT_FOUND"
        with service.work(scopes[other]) as uow:
            assert (
                uow.artifacts.session.scalar(
                    select(ArtifactRow).where(ArtifactRow.id == artifact.artifact_id)
                )
                is None
            )


def test_real_revocation_and_expiry_block_refreshed_download(artifacts, pipeline, admin_engine):
    service, _ = artifacts
    identity, scope = pipeline[2][0], pipeline[3][0]
    artifact = service.stage(identity, scope.project_id, io.BytesIO(b"private"))
    publish_diagnostic(service, scope, artifact.artifact_id)
    expired = identity.model_copy(update={"expires_at": datetime.now(UTC) - timedelta(seconds=1)})
    with pytest.raises(BackendError) as error:
        service.head(expired, scope.project_id, artifact.artifact_id)
    assert error.value.code == "AUTH_INVALID"
    with admin_engine.begin() as conn:
        conn.execute(
            update(MembershipRow)
            .where(
                MembershipRow.tenant_id == scope.tenant_id,
                MembershipRow.user_id == scope.principal_id,
            )
            .values(active=False)
        )
    with pytest.raises(BackendError):
        service.head(identity, scope.project_id, artifact.artifact_id)


@pytest.mark.parametrize(
    "change",
    [
        {"checksum": "sha256:" + "0" * 64},
        {"storage_key": "0" * 32},
        {"byte_length": 999},
        {"state": "uploading"},
    ],
)
def test_real_database_prevents_content_identity_and_lifecycle_rewrite(artifacts, pipeline, change):
    service, _ = artifacts
    identity, scope = pipeline[2][0], pipeline[3][0]
    artifact = service.stage(identity, scope.project_id, io.BytesIO(b"private"))
    with pytest.raises(BackendError):
        with service.work(scope) as uow:
            uow.artifacts.session.execute(
                update(ArtifactRow).where(ArtifactRow.id == artifact.artifact_id).values(**change)
            )
            uow.commit()


def test_real_corruption_and_changed_namespace_fail_before_download(artifacts, pipeline, tmp_path):
    service, store = artifacts
    identity, scope = pipeline[2][0], pipeline[3][0]
    artifact = service.stage(identity, scope.project_id, io.BytesIO(b"private"))
    with service.work(scope) as uow:
        record = uow.artifacts.get(artifact.artifact_id)
    (store.root / record.storage_key).write_bytes(b"damaged")
    with pytest.raises(BackendError) as error:
        service.verify_staged(identity, scope.project_id, artifact.artifact_id)
    assert error.value.code == "ARTIFACT_CORRUPT"
    service._store = LocalArtifactStore(tmp_path / "other-namespace")
    with pytest.raises(BackendError) as error:
        service.verify_staged(identity, scope.project_id, artifact.artifact_id)
    assert error.value.code == "ARTIFACT_BACKEND_UNAVAILABLE"


def test_real_arrays_and_failed_upload_metadata(artifacts, pipeline):
    service, store = artifacts
    identity, scope = pipeline[2][0], pipeline[3][0]
    with numpy_payload({"u": np.arange(12, dtype=float)}) as source:
        artifact = service.stage(
            identity, scope.project_id, source, format="npz", media_type="application/x-npz"
        )
    assert service.verify_staged(identity, scope.project_id, artifact.artifact_id).checksum
    bad = io.BytesIO()
    np.save(bad, np.array([object()], dtype=object), allow_pickle=True)
    bad.seek(0)
    with pytest.raises(BackendError) as error:
        service.stage(identity, scope.project_id, bad, format="npy", media_type="application/x-npy")
    assert error.value.code == "ARTIFACT_ARRAY_INVALID"
    with service.work(scope) as uow:
        states = tuple(uow.artifacts.session.scalars(select(ArtifactRow.state)))
    assert sorted(states) == ["failed", "staged"]
    assert len(list(store.root.rglob("*.npz"))) == 1
    assert not list(store.root.rglob("*.npy"))


def test_real_attempt_cleanup_is_scoped_idempotent_and_preserves_published(artifacts, pipeline):
    service, store = artifacts
    identity, scope = pipeline[2][0], pipeline[3][0]
    attempt = uuid4()  # Reserved upload grouping only; M13 adds actual job/attempt ownership.
    artifacts = [
        service.stage(identity, scope.project_id, io.BytesIO(b"x"), attempt_id=attempt)
        for _ in range(3)
    ]
    publish_diagnostic(service, scope, artifacts[0].artifact_id)
    removed = service.cleanup_unpublished_attempt(identity, scope.project_id, attempt)
    assert set(removed) == {item.artifact_id for item in artifacts[1:]}
    assert service.cleanup_unpublished_attempt(identity, scope.project_id, attempt) == ()
    assert service.head(identity, scope.project_id, artifacts[0].artifact_id).state == "published"
    assert len(list(store.root.rglob("*.bin"))) == 1


def test_real_linked_model_soft_delete_hides_artifact(
    artifacts, pipeline, cantilever, admin_engine
):
    service, _ = artifacts
    publication, _ = pipeline[4](cantilever)
    identity, scope = pipeline[2][0], pipeline[3][0]
    artifact = service.stage(
        identity,
        scope.project_id,
        io.BytesIO(b"private"),
        revision_id=publication.revision.revision_id,
    )
    publish_diagnostic(service, scope, artifact.artifact_id)
    with admin_engine.begin() as conn:
        conn.execute(
            update(ModelRow)
            .where(ModelRow.id == artifact.model_id)
            .values(deleted_at=datetime.now(UTC))
        )
    with pytest.raises(BackendError) as error:
        service.head(identity, scope.project_id, artifact.artifact_id)
    assert error.value.code == "RESOURCE_NOT_FOUND"


def test_real_revocation_during_io_leaves_no_downloadable_blob(artifacts, pipeline, admin_engine):
    service, store = artifacts
    identity, scope = pipeline[2][0], pipeline[3][0]

    class RevokedDuringRead(io.BytesIO):
        def read(self, size=-1):
            data = super().read(size)
            if not data:
                with admin_engine.begin() as conn:
                    conn.execute(
                        update(MembershipRow)
                        .where(
                            MembershipRow.tenant_id == scope.tenant_id,
                            MembershipRow.user_id == scope.principal_id,
                        )
                        .values(active=False)
                    )
            return data

    with pytest.raises(BackendError):
        service.stage(identity, scope.project_id, RevokedDuringRead(b"private staged bytes"))
    assert not list(store.root.rglob("*.bin"))
    with admin_engine.connect() as conn:
        rows = tuple(
            conn.execute(
                select(ArtifactRow.state).where(ArtifactRow.project_id == scope.project_id)
            ).scalars()
        )
    assert rows == ("uploading",)  # Revoked actor cannot mark failed; M36 can reap it.
