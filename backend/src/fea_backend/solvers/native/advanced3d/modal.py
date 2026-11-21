"""Reciprocal eigenproblem M phi = mu K phi; no fictitious rotational masses."""

from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.linalg import eigh, solve_triangular

from fea_backend.domain.advanced3d import (
    DirectionMass,
    MassDefinition,
    ModalAdmissionBound,
    ModalResult,
    ModalSettings,
    ModalSparseDiagnostics,
    Mode,
)
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import (
    check_cancel,
    dependency,
    projection,
    source_hash,
    spd,
)
from fea_backend.solvers.native.advanced3d.mass import assemble_mass
from fea_backend.solvers.native.advanced3d.mass_factor import assemble_mass_factor
from fea_backend.solvers.native.advanced3d.sparse_admission import admitted_pairs
from fea_backend.solvers.native.advanced3d.sparse_mass_range import factor_accessible_mass
from fea_backend.solvers.native.elements import Array
from fea_backend.solvers.native.shell.kernel import assemble


@dataclass(frozen=True)
class ModalState:
    result: ModalResult
    stiffness: Any
    mass: Any
    shapes: Array


def solve_modal(
    model: AnalysisModel, mass: MassDefinition, settings: ModalSettings, *, cancelled: Any = None
) -> ModalState:
    check_cancel(cancelled)
    diagnostics = None
    T = projection(model, settings.max_reduced_dofs)
    K, _, _, _, _ = assemble(model, None, False)
    sparse = settings.method == "reciprocal_sparse_coordinate/1"
    if sparse:
        physical = assemble_mass_factor(model, mass, cancelled=cancelled)
        assembled = physical.mass
    else:
        assembled = assemble_mass(model, mass)
    M = assembled.matrix
    if sparse:
        Kr, Mr = (T.T @ K @ T).tocsc(), (T.T @ M @ T).tocsc()
        F = (T.T @ physical.factor).tocsc()
        admission, pairs = admitted_pairs(
            Kr,
            F,
            settings.modes,
            tolerance=min(settings.residual_tolerance, settings.orthogonality_tolerance, 1e-9),
            cancelled=cancelled,
        )
        eigenvalues, reduced = pairs.eigenvalues, pairs.vectors.copy()
        finite_count = admission.finite_modes
    else:
        Kr, Mr = (T.T @ K @ T).toarray(), (T.T @ M @ T).toarray()
        scale, factor, _ = spd(Kr)
        L = np.tril(factor[0])
        mass_scaled = Mr * scale[:, None] * scale[None, :]
        left = solve_triangular(L, mass_scaled, lower=True)
        reciprocal = solve_triangular(L, left.T, lower=True).T
        mu, vectors = eigh((reciprocal + reciprocal.T) / 2)
        threshold = max(float(mu[-1]), 1e-300) * max(len(mu), 1) * 32 * np.finfo(float).eps
        if mu[0] < -threshold:
            raise BackendError("MASS_NOT_PSD", "Mass matrix is not positive semidefinite")
        finite = np.flatnonzero(mu > threshold)[::-1]
        # Distinguish unresolved high finite frequencies from genuinely massless DOFs.
        active = np.flatnonzero(np.diag(Mr) > 0)
        if len(active):
            diagonal = np.sqrt(np.diag(Mr)[active])
            normalized_mass = Mr[np.ix_(active, active)] / np.outer(diagonal, diagonal)
            mass_eigenvalues = eigh(normalized_mass, eigvals_only=True)
            mass_tolerance = mass_eigenvalues[-1] * len(active) * 32 * np.finfo(float).eps
            rank = int(np.count_nonzero(mass_eigenvalues > mass_tolerance))
            if rank != len(finite):
                raise BackendError(
                    "MODAL_FREQUENCY_RANGE", "Finite frequency range exceeds numerical resolution"
                )
        if len(finite) < settings.modes:
            raise BackendError(
                "MODAL_MODE_COUNT",
                f"Requested {settings.modes}; resolved finite modes {len(finite)}",
            )
        selected = finite[: settings.modes]
        # A request may not cut through an unresolved/repeated eigenspace.
        if (
            len(finite) > settings.modes
            and abs(mu[finite[settings.modes]] / mu[selected[-1]] - 1) < 1e-8
        ):
            raise BackendError(
                "MODAL_REPEATED_GROUP_TRUNCATED", "Include the entire repeated-frequency group"
            )
        eigenvalues = 1 / mu[selected]
        reduced = scale[:, None] * solve_triangular(L.T, vectors[:, selected], lower=False)
        finite_count = len(finite)
    full = np.asarray(T @ reduced)
    translations = [e.index for e in model.dof_map.entries if e.dof.startswith("U")]
    modes = []
    influence = np.array(
        [[float(e.dof == d) for d in ("UX", "UY", "UZ")] for e in model.dof_map.entries]
    )
    b = np.asarray(T.T @ M @ influence)
    for i, value in enumerate(eigenvalues):
        pivot = translations[int(np.argmax(np.abs(full[translations, i])))]
        amplitude = full[pivot, i]
        if abs(amplitude) < 1e-300:
            raise BackendError("MODAL_NORMALIZATION", "Mode has no represented translation")
        full[:, i] /= amplitude
        reduced[:, i] /= amplitude
        modal_mass = float(full[:, i] @ M @ full[:, i])
        gamma = np.asarray(full[:, i] @ M @ influence) / modal_mass
        elastic, inertia = Kr @ reduced[:, i], value * Mr @ reduced[:, i]
        error = float(
            np.linalg.norm(elastic - inertia)
            / max(np.linalg.norm(elastic), np.linalg.norm(inertia), 1e-300)
        )
        if error > settings.residual_tolerance:
            raise BackendError("MODAL_RESIDUAL", "Eigenpair failed independent residual check")
        omega = float(np.sqrt(value))
        modes.append(
            Mode(
                index=i + 1,
                frequency_hz=omega / (2 * np.pi),
                period_s=2 * np.pi / omega,
                eigenvalue_rad2_s2=float(value),
                shape=tuple(full[:, i]),
                modal_mass_kg=modal_mass,
                participation_xyz=tuple(gamma),
                effective_mass_xyz_kg=tuple(gamma**2 * modal_mass),
                residual_relative=error,
            )
        )
    norms = np.sqrt([m.modal_mass_kg for m in modes])
    normalized = full / norms[None, :]
    orthogonality = float(np.max(np.abs(normalized.T @ M @ normalized - np.eye(len(modes)))))
    stiffness_gram = (
        normalized.T @ K @ normalized / np.sqrt(eigenvalues[:, None] * eigenvalues[None, :])
    )
    orthogonality = max(orthogonality, float(np.max(np.abs(stiffness_gram - np.eye(len(modes))))))
    if orthogonality > settings.orthogonality_tolerance:
        raise BackendError("MODAL_ORTHOGONALITY", "Modal mass/stiffness orthogonality failed")
    if sparse:
        mass_range = factor_accessible_mass(F, b, maxiter=1000, cancelled=cancelled)
        accessible = mass_range.accessible_mass
        diagnostics = ModalSparseDiagnostics(
            reduced_dofs=pairs.reduced_dofs,
            finite_modes=admission.finite_modes,
            massless_dofs=admission.massless_dofs,
            requested_modes=settings.modes,
            matrix_nnz=pairs.matrix_nnz,
            pair_factor_nnz=pairs.factor_nnz,
            mass_factor_columns=F.shape[1],
            mass_factor_nnz=mass_range.factor_nnz,
            arpack_inverse_applications=pairs.arpack_inverse_applications,
            refinement_inverse_applications=pairs.solves - pairs.arpack_inverse_applications,
            inverse_applications=pairs.solves,
            refinement_steps=pairs.refinement_steps,
            projected_modes=pairs.refinement_steps * settings.modes,
            arpack_iteration_limit=pairs.iteration_limit,
            eigenpair_tolerance=min(
                settings.residual_tolerance, settings.orthogonality_tolerance, 1e-9
            ),
            eigenpair_elapsed_seconds=pairs.elapsed_seconds,
            stiffness=ModalAdmissionBound(**vars(admission.stiffness)),
            active_mass=ModalAdmissionBound(**vars(admission.active_mass)),
            reciprocal_lower=admission.reciprocal_lower,
            reciprocal_upper=admission.reciprocal_upper,
            range_iterations_xyz=mass_range.iterations,
            range_residuals_xyz=tuple(mass_range.residuals),
            range_condition_estimates_xyz=mass_range.condition_estimates,
        )
    else:
        # Full finite reciprocal basis for the unchanged dense method.
        all_reduced = scale[:, None] * solve_triangular(L.T, vectors[:, finite], lower=False)
        accessible = np.sum((all_reduced.T @ b) ** 2 / mu[finite, None], axis=0)
    represented = np.diag(influence.T @ M @ influence)
    captured = np.sum([m.effective_mass_xyz_kg for m in modes], axis=0)
    direction_mass = tuple(
        DirectionMass(
            direction=d,
            represented_mass_kg=float(represented[j]),
            accessible_mass_kg=float(accessible[j]),
            captured_mass_kg=float(captured[j]),
            accessible_ratio=float(captured[j] / accessible[j])
            if accessible[j] > 1e-20 * max(represented[j], 1e-300)
            else None,
        )
        for j, d in enumerate(("UX", "UY", "UZ"))
    )
    check_cancel(cancelled)
    return ModalState(
        ModalResult(
            solver_diagnostics=diagnostics,
            method=settings.method or "reciprocal_symmetric_dense/1",
            dependency_hash=dependency(model, mass, settings),
            runtime_source_hash=source_hash(),
            mass_hash=assembled.input_hash,
            mass_definition=mass,
            settings=settings,
            modes=tuple(modes),
            direction_mass=direction_mass,
            mass_contributions=assembled.contributions,
            reduced_dofs=T.shape[1],
            resolved_finite_modes=finite_count,
            orthogonality_error=orthogonality,
        ),
        K,
        M,
        full,
    )
