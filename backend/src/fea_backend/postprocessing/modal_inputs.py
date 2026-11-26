"""Freeze explicit mass/modal inputs against the complete compiled state."""

from typing import Any

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.mesh_binding import FrozenMeshBinding
from fea_backend.domain.modal import FrozenModalInput, ModalInput
from fea_backend.domain.serialization import contract_hash as contract_hash
from fea_backend.errors import BackendError
from fea_backend.preprocessing.modal_geometry import build_modal_geometry
from fea_backend.solvers.native.advanced3d.common import (
    check_cancel,
    dependency,
    projection,
    source_hash,
)
from fea_backend.solvers.native.advanced3d.mass import assemble_mass
from fea_backend.solvers.native.modal.matrices import is_planar


def freeze_modal_inputs(
    model: AnalysisModel,
    analysis: ModalInput,
    *,
    mesh: FrozenMeshBinding | None = None,
    cancelled: Any = None,
) -> FrozenModalInput:
    """Resolve mass contributions before solve; no eigensolver or publication here."""
    check_cancel(cancelled)
    start_source = source_hash()
    if len(model.dof_map.entries) > 6000 or len(model.elements) > 2000 or len(model.cases) > 32:
        raise BackendError(
            "MODAL_INPUT_RESOURCE_LIMIT", "Compiled modal input exceeds kernel limits"
        )
    T = projection(model, analysis.settings.max_reduced_dofs)
    constraints = model.dof_map if is_planar(model) else model.spatial_reduction
    assert constraints is not None
    mass = assemble_mass(model, analysis.mass)
    frozen = FrozenModalInput(
        solver_diagnostics_version=(
            "native-modal-sparse-diagnostics/1"
            if analysis.settings.method == "reciprocal_sparse_coordinate/1"
            else None
        ),
        reference_version=analysis.settings.verification,
        modal_dependency_hash=dependency(model, analysis.mass, analysis.settings),
        revision_id=model.revision_id,
        source_revision_hash=mesh.source_revision_hash if mesh else model.revision_hash,
        compiled_revision_hash=model.revision_hash,
        compiled_hash=model.compiled_hash,
        compiled_dependency_hash=dependency(model),
        constraint_hash=contract_hash(constraints),
        runtime_source_hash=start_source,
        compiler_version=model.compiler_version,
        mesh=mesh,
        analysis=analysis,
        mass_hash=mass.input_hash,
        mass_contributions=mass.contributions,
        physical_dofs=T.shape[0],
        reduced_dofs=T.shape[1],
        dof_keys=tuple((e.node_id, e.dof) for e in model.dof_map.entries),
        geometry=build_modal_geometry(model, mesh),
    )
    check_cancel(cancelled)
    if source_hash() != start_source:
        raise BackendError(
            "MODAL_INPUT_SOURCE_CHANGED", "Source changed while freezing modal input"
        )
    return frozen
