"""Fail-closed modal quality gate; never calls solve_modal or trusts its metrics.

Reuses physical assembly, independently rebuilds frozen K/M/T and recomputes
all quality/participation data from raw shapes. This is an internal component;
its report alone is not authorization to publish a production result.
"""

from typing import Any

import numpy as np
from pydantic import ValidationError

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.modal import (
    FrozenModalInput,
    ModalQualityMetric,
    ModalQualityReport,
    ModalRawResult,
    ModalSparseReferenceEvidence,
)
from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal_inputs import contract_hash, freeze_modal_inputs
from fea_backend.postprocessing.modal_reference import ModalReference, modal_reference
from fea_backend.postprocessing.modal_sparse_reference import (
    SparseReference,
    sparse_modal_reference,
)
from fea_backend.solvers.native.advanced3d.common import (
    check_cancel,
    dependency,
    projection,
    source_hash,
)
from fea_backend.solvers.native.advanced3d.mass import assemble_mass
from fea_backend.solvers.native.elements import Array


def verify_modal_result(
    model: AnalysisModel,
    frozen: FrozenModalInput,
    raw: ModalRawResult,
    *,
    cancelled: Any = None,
) -> ModalQualityReport:
    """Reject malformed/foreign output; return failed reports for numerical errors."""
    try:
        # model_copy/update and in-process adapters are not validation boundaries.
        frozen = FrozenModalInput.model_validate(frozen.model_dump(mode="json"))
        raw = ModalRawResult.model_validate(raw.model_dump(mode="json"))
    except ValidationError as exc:
        raise BackendError(
            "MODAL_QUALITY_INVALID_RAW", "Invalid modal input or output contract"
        ) from exc
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            return _verify(model, frozen, raw, cancelled)
    except (np.linalg.LinAlgError, FloatingPointError, OverflowError) as exc:
        raise BackendError(
            "MODAL_QUALITY_NUMERICS", "Modal verification cannot resolve output"
        ) from exc


def _verify(
    model: AnalysisModel, frozen: FrozenModalInput, raw: ModalRawResult, cancelled: Any
) -> ModalQualityReport:
    check_cancel(cancelled)
    actual = freeze_modal_inputs(model, frozen.analysis, mesh=frozen.mesh, cancelled=cancelled)
    expected_hash = contract_hash(actual)
    result = raw.result
    if (
        actual != frozen
        or raw.input_hash != expected_hash
        or result.runtime_source_hash != frozen.runtime_source_hash
        or result.dependency_hash
        != dependency(model, frozen.analysis.mass, frozen.analysis.settings)
        or result.mass_hash != frozen.mass_hash
        or result.mass_definition != frozen.analysis.mass
        or result.settings != frozen.analysis.settings
        or result.method != (frozen.analysis.settings.method or "reciprocal_symmetric_dense/1")
        or result.mass_contributions != frozen.mass_contributions
        or result.reduced_dofs != frozen.reduced_dofs
        or (result.solver_diagnostics.version if result.solver_diagnostics else None)
        != frozen.solver_diagnostics_version
    ):
        raise BackendError("MODAL_QUALITY_BINDING", "Modal raw output differs from frozen inputs")
    modes = result.modes
    count = frozen.analysis.settings.modes
    if (
        len(modes) != count
        or tuple(m.index for m in modes) != tuple(range(1, count + 1))
        or any(len(m.shape) != frozen.physical_dofs for m in modes)
        or tuple(d.direction for d in result.direction_mass) != ("UX", "UY", "UZ")
    ):
        raise BackendError("MODAL_QUALITY_DIMENSIONS", "Wrong modal rows, indices or directions")
    T = projection(model, frozen.analysis.settings.max_reduced_dofs)
    from fea_backend.solvers.native.modal.matrices import stiffness

    K = stiffness(model)
    M = assemble_mass(model, frozen.analysis.mass).matrix
    Kr, Mr = (T.T @ K @ T).tocsc(), (T.T @ M @ T).tocsc()
    influence = np.array(
        [[float(e.dof == d) for d in ("UX", "UY", "UZ")] for e in model.dof_map.entries]
    )
    b = np.asarray(T.T @ M @ influence)
    eigenvalues = np.asarray([m.eigenvalue_rad2_s2 for m in modes])
    reference: ModalReference | SparseReference
    evidence = None
    if frozen.reference_version == "sparse_inertia/1":
        reference = sparse_modal_reference(Kr, Mr, b, eigenvalues, cancelled=cancelled)
        finite_count = reference.finite_modes
        evidence = ModalSparseReferenceEvidence(
            reduced_dofs=frozen.reduced_dofs,
            finite_modes=finite_count,
            matrix_nnz=reference.matrix_nnz,
            max_factor_nnz=reference.max_factor_nnz,
            factorizations=reference.factorizations,
            brackets=reference.brackets,
            accessible_error_bound_kg=tuple(reference.accessible_error_bound),
        )
    else:
        reference = modal_reference(Kr.toarray(), Mr.toarray(), b)
        # Keep the selected solver's representation for reported residual checks.
        # Sparse/dense accumulation can differ after bending-force cancellation;
        # the spectral reference remains independent of that representation.
        if result.method != "reciprocal_sparse_coordinate/1":
            Kr, Mr = Kr.toarray(), Mr.toarray()
        finite_count = len(reference.eigenvalues)
        if (
            count < finite_count
            and abs(reference.eigenvalues[count] / reference.eigenvalues[count - 1] - 1) < 1e-8
        ):
            raise BackendError(
                "MODAL_QUALITY_REPEATED_GROUP", "Requested modes truncate a repeated group"
            )
    if count > finite_count or result.resolved_finite_modes != finite_count:
        raise BackendError("MODAL_QUALITY_MODE_COUNT", "Wrong finite modal rank or requested count")
    check_cancel(cancelled)
    settings = frozen.analysis.settings
    metrics: list[ModalQualityMetric] = []

    def metric(name: str, error: float, limit: float = 1e-8, mode: int | None = None) -> None:
        if not np.isfinite(error):
            raise BackendError("MODAL_QUALITY_NUMERICS", "Nonfinite modal quality metric")
        metrics.append(ModalQualityMetric(name=name, error=error, limit=limit, mode_index=mode))

    def relative(a: Array, b: Array) -> float:
        return float(
            np.max(np.abs(a - b), initial=0)
            / max(float(np.max(np.abs(a), initial=0)), float(np.max(np.abs(b), initial=0)), 1e-300)
        )

    shapes = np.asarray([m.shape for m in modes]).T
    representatives = (
        model.spatial_reduction.representatives
        if model.spatial_reduction
        else model.dof_map.free_indices
    )
    reduced = shapes[list(representatives)]
    translations = [e.index for e in model.dof_map.entries if e.dof.startswith("U")]
    modal_masses = np.zeros(count)
    effective = np.zeros((count, 3))
    eigenvalues = np.asarray([m.eigenvalue_rad2_s2 for m in modes])
    for i, mode in enumerate(modes):
        check_cancel(cancelled)
        phi, q = shapes[:, i], reduced[:, i]
        metric("constraint_shape", relative(phi, np.asarray(T @ q)), mode=mode.index)
        pivot = phi[translations[int(np.argmax(np.abs(phi[translations])))]]
        metric("normalization", abs(float(pivot) - 1), mode=mode.index)
        elastic, inertia = Kr @ q, mode.eigenvalue_rad2_s2 * Mr @ q
        residual = float(
            np.linalg.norm(elastic - inertia)
            / max(float(np.linalg.norm(elastic)), float(np.linalg.norm(inertia)), 1e-300)
        )
        metric("eigen_residual", residual, settings.residual_tolerance, mode.index)
        metric("reported_residual", abs(residual - mode.residual_relative), 1e-12, mode.index)
        metric(
            "frequency",
            abs(mode.frequency_hz * 2 * np.pi / np.sqrt(eigenvalues[i]) - 1),
            mode=mode.index,
        )
        metric("period", abs(mode.period_s * mode.frequency_hz - 1), mode=mode.index)
        if isinstance(reference, SparseReference):
            low, high, _, _ = reference.brackets[i]
            metric(
                "eigenvalue_enclosure_relative",
                max(abs(eigenvalues[i] / low - 1), abs(eigenvalues[i] / high - 1)),
                mode=mode.index,
            )
        else:
            metric(
                "lowest_eigenvalue",
                abs(eigenvalues[i] / reference.eigenvalues[i] - 1),
                mode=mode.index,
            )
        modal_masses[i] = float(phi @ M @ phi)
        if modal_masses[i] <= 0:
            raise BackendError("MODAL_QUALITY_MODAL_MASS", "Nonpositive modal mass")
        gamma = np.asarray(phi @ M @ influence) / modal_masses[i]
        effective[i] = gamma**2 * modal_masses[i]
        metric("modal_mass", abs(mode.modal_mass_kg / modal_masses[i] - 1), mode=mode.index)
        metric(
            "participation", relative(np.asarray(mode.participation_xyz), gamma), mode=mode.index
        )
        metric(
            "effective_mass",
            relative(np.asarray(mode.effective_mass_xyz_kg), effective[i]),
            mode=mode.index,
        )
    normalized = shapes / np.sqrt(modal_masses)[None, :]
    identity = np.eye(count)
    mass_error = float(np.max(np.abs(normalized.T @ M @ normalized - identity)))
    stiffness_error = float(
        np.max(
            np.abs(
                normalized.T @ K @ normalized / np.sqrt(np.outer(eigenvalues, eigenvalues))
                - identity
            )
        )
    )
    metric("mass_orthogonality", mass_error, settings.orthogonality_tolerance)
    metric("stiffness_orthogonality", stiffness_error, settings.orthogonality_tolerance)
    metric(
        "reported_orthogonality",
        abs(max(mass_error, stiffness_error) - result.orthogonality_error),
        1e-12,
    )
    represented = np.diag(influence.T @ M @ influence)
    accessible = reference.accessible_mass
    captured = np.sum(effective, axis=0)
    metric(
        "represented_mass",
        relative(np.asarray([d.represented_mass_kg for d in result.direction_mass]), represented),
    )
    metric(
        "accessible_mass",
        relative(np.asarray([d.accessible_mass_kg for d in result.direction_mass]), accessible),
    )
    metric(
        "captured_mass",
        relative(np.asarray([d.captured_mass_kg for d in result.direction_mass]), captured),
    )
    for j, direction in enumerate(result.direction_mass):
        if accessible[j] > 1e-20 * max(represented[j], 1e-300):
            ratio = float(captured[j] / accessible[j])
            if direction.accessible_ratio is None:
                raise BackendError("MODAL_QUALITY_COVERAGE", "Missing accessible mass ratio")
            metric(f"{direction.direction}_mass_ratio", abs(direction.accessible_ratio - ratio))
        elif direction.accessible_ratio is not None:
            raise BackendError("MODAL_QUALITY_COVERAGE", "Unavailable direction has a mass ratio")
    check_cancel(cancelled)
    if source_hash() != frozen.runtime_source_hash:
        raise BackendError(
            "MODAL_QUALITY_SOURCE_CHANGED", "Source changed during modal quality check"
        )
    return ModalQualityReport(
        reference_version=frozen.reference_version,
        sparse_reference=evidence,
        status="failed" if any(m.error > m.limit for m in metrics) else "passed",
        input_hash=expected_hash,
        raw_hash=contract_hash(raw),
        runtime_source_hash=frozen.runtime_source_hash,
        metrics=tuple(metrics),
    )
