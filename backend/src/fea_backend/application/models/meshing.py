"""Immutable revision validation and quality-gated publication of mesh input artifacts."""

import io
from uuid import UUID

from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.application.models.preprocessing import RevisionPreprocessor
from fea_backend.domain.mesh import MeshBuildResult, MeshRequest, MeshSettings, PublishedMesh
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError
from fea_backend.preprocessing.meshing import build_mesh, mesh_hash


class RevisionMesher:
    def __init__(self, preprocessing: RevisionPreprocessor, artifacts: ArtifactService) -> None:
        self.preprocessing, self.artifacts = preprocessing, artifacts

    def validate(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        revision_id: UUID,
        settings: MeshSettings,
    ) -> MeshBuildResult:
        model, revision_hash = self.preprocessing._load(identity, project_id, revision_id)
        result = build_mesh(MeshRequest(model=model, revision_id=revision_id, settings=settings))
        if result.quality.revision_hash != revision_hash:
            raise BackendError("REVISION_HASH_MISMATCH", "Mesh differs from immutable revision")
        return result

    def publish(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        revision_id: UUID,
        settings: MeshSettings,
    ) -> PublishedMesh:
        self.artifacts.authorization.require(identity, project_id, "analysis:submit")
        result = self.validate(identity, project_id, revision_id, settings)
        mesh = result.mesh
        if mesh is None or not result.quality.passed or mesh.mesh_hash != mesh_hash(mesh):
            raise BackendError(
                "MESH_INVALID", "Mesh topology/quality did not pass; inspect mesh-validation"
            )
        payload = mesh.model_dump_json().encode()
        staged = self.artifacts.stage(
            identity,
            project_id,
            io.BytesIO(payload),
            format="json",
            media_type="application/json",
            kind="input",
            revision_id=revision_id,
        )
        verified = self.artifacts.verify_staged(identity, project_id, staged.artifact_id)
        if verified != staged:
            raise BackendError("ARTIFACT_CORRUPT", "Mesh staging metadata changed")
        _, scope = self.artifacts.authorization.revalidate(identity, project_id, "analysis:submit")
        self.artifacts.authorization.revalidate(identity, project_id, "model:read")
        with self.artifacts.work(scope) as uow:
            current = uow.artifacts.get(staged.artifact_id)
            if (
                current.created_by,
                current.revision_id,
                current.job_id,
                current.kind,
                current.checksum,
            ) != (scope.principal_id, revision_id, None, "input", staged.checksum):
                raise BackendError("ARTIFACT_SCOPE_INVALID", "Mesh input artifact binding changed")
            descriptor = uow.artifacts.transition(
                staged.artifact_id, "staged", "published"
            ).public()
            uow.commit()
        return PublishedMesh(
            revision_id=revision_id,
            revision_hash=mesh.revision_hash,
            mesh_hash=mesh.mesh_hash,
            cache_key=mesh.cache_key,
            nodes=len(mesh.nodes),
            elements=len(mesh.elements),
            render_facets=len(mesh.render_facets),
            render_members=len(mesh.render_members),
            artifact=descriptor,
            quality=result.quality,
        )
