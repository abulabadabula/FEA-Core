"""Pure source/mesh binding and deterministic replay across the process boundary."""

from uuid import UUID

from fea_backend.domain.mesh import AnalysisMesh, MeshRequest
from fea_backend.domain.mesh_binding import FrozenMeshBinding, MeshElementBinding
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.errors import BackendError
from fea_backend.preprocessing.meshing import build_mesh, implementation_hash


def mesh_elements(mesh: AnalysisMesh) -> tuple[MeshElementBinding, ...]:
    parents = {e.source_id: e.source_id for e in mesh.elements}
    spans: dict[str, tuple[float, float]] = {}
    if mesh.generation is not None:
        parents = {e.generated_id: e.source_id for e in mesh.generation.element_sources}
        spans = {s.generated_element_id: (s.start_m, s.end_m) for s in mesh.generation.member_spans}
    return tuple(
        MeshElementBinding(
            analysis_id=e.analysis_id,
            input_id=e.source_id,
            source_id=parents[e.source_id],
            member_span_m=spans.get(e.source_id),
        )
        for e in mesh.elements
    )


def resolve_mesh(
    source: CanonicalModel,
    revision_id: UUID,
    revision_hash: str,
    mesh: AnalysisMesh,
    binding: FrozenMeshBinding | None = None,
) -> CanonicalModel:
    if content_hash(source) != revision_hash or (mesh.revision_id, mesh.revision_hash) != (
        revision_id,
        revision_hash,
    ):
        raise BackendError("MESH_REVISION_MISMATCH", "Mesh belongs to a different source revision")
    if mesh.implementation_hash != implementation_hash():
        raise BackendError(
            "PINNED_MESH_UNAVAILABLE", "Mesh implementation differs; publish a fresh mesh"
        )
    replay = build_mesh(MeshRequest(model=source, revision_id=revision_id, settings=mesh.settings))
    if replay.mesh is None or replay.mesh != mesh:
        raise BackendError(
            "MESH_INTEGRITY_INVALID", "Mesh differs from deterministic source replay"
        )
    analysis = mesh.generation.generated_model if mesh.generation is not None else source
    if binding is not None and (
        binding.checksum != digest(mesh.model_dump_json().encode())
        or binding.byte_length != len(mesh.model_dump_json().encode())
        or binding.mesh_hash != mesh.mesh_hash
        or binding.cache_key != mesh.cache_key
        or binding.source_revision_hash != revision_hash
        or binding.analysis_model_hash != content_hash(analysis)
        or binding.implementation_hash != mesh.implementation_hash
        or binding.generator_version != mesh.generator_version
        or binding.elements != mesh_elements(mesh)
    ):
        raise BackendError("MESH_INTEGRITY_INVALID", "Frozen mesh binding differs from input")
    return analysis
