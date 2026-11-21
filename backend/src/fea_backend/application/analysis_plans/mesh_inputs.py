"""Authorized bounded mesh reads and immutable execution bindings."""

from uuid import UUID

from pydantic import ValidationError

from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.domain.artifacts import ArtifactDescriptor
from fea_backend.domain.contracts import AnalysisPlan
from fea_backend.domain.mesh import AnalysisMesh
from fea_backend.domain.mesh_binding import FrozenMeshBinding, MeshSelection
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.preprocessing.mesh_execution import mesh_elements, resolve_mesh


class MeshInputs:
    def __init__(self, artifacts: ArtifactService) -> None:
        self.artifacts = artifacts

    @staticmethod
    def require_descriptor(value: ArtifactDescriptor, revision_id: UUID) -> None:
        if (
            (
                value.revision_id,
                value.kind,
                value.format,
                value.media_type,
                value.job_id,
                value.attempt_id,
            )
            != (revision_id, "input", "json", "application/json", None, None)
            or value.byte_length is None
            or not 0 < value.byte_length <= 8388608
        ):
            raise BackendError(
                "MESH_ARTIFACT_INVALID", "Published mesh input must bind this revision"
            )

    def available(
        self, identity: AuthenticatedIdentity, project_id: UUID, plan: AnalysisPlan
    ) -> None:
        if plan.execution is None or plan.execution.mesh is None:
            return
        binding = plan.execution.mesh
        value = self.artifacts.reauthorize(identity, project_id, binding.artifact_id)
        self.require_descriptor(value, plan.revision_id)
        if (value.checksum, value.byte_length) != (binding.checksum, binding.byte_length):
            raise BackendError(
                "MESH_INTEGRITY_INVALID", "Mesh metadata differs from frozen reference"
            )

    def load(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        revision_id: UUID,
        source_hash: str,
        source: CanonicalModel,
        selection: MeshSelection,
    ) -> tuple[AnalysisMesh, CanonicalModel, FrozenMeshBinding]:
        data = bytearray()
        with self.artifacts.open_range(identity, project_id, selection.artifact_id) as (
            descriptor,
            chunks,
        ):
            self.require_descriptor(descriptor, revision_id)
            for chunk in chunks:
                self.artifacts.reauthorize(identity, project_id, selection.artifact_id)
                data.extend(chunk)
                if len(data) > 8388608:
                    raise BackendError("MESH_ARTIFACT_INVALID", "Mesh exceeds input byte budget")
        current = self.artifacts.reauthorize(identity, project_id, selection.artifact_id)
        if current != descriptor:
            raise BackendError("MESH_INTEGRITY_INVALID", "Mesh metadata changed while loading")
        try:
            mesh = AnalysisMesh.model_validate_json(bytes(data))
        except ValidationError:
            raise BackendError(
                "MESH_ARTIFACT_INVALID", "Input is not a valid analysis mesh"
            ) from None
        if bytes(data) != mesh.model_dump_json().encode():
            raise BackendError(
                "MESH_ARTIFACT_INVALID", "Mesh requires canonical typed serialization"
            )
        if mesh.mesh_hash != selection.mesh_hash:
            raise BackendError(
                "MESH_HASH_CONFLICT", "Selected mesh hash differs from published input"
            )
        model = resolve_mesh(source, revision_id, source_hash, mesh)
        assert descriptor.checksum is not None and descriptor.byte_length is not None
        binding = FrozenMeshBinding(
            artifact_id=selection.artifact_id,
            checksum=descriptor.checksum,
            byte_length=descriptor.byte_length,
            mesh_hash=mesh.mesh_hash,
            cache_key=mesh.cache_key,
            source_revision_hash=source_hash,
            analysis_model_hash=content_hash(model),
            implementation_hash=mesh.implementation_hash,
            generator_version=mesh.generator_version,
            elements=mesh_elements(mesh),
        )
        return mesh, model, binding
