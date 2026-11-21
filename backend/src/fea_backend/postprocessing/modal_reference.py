"""Independent dense modal spectrum and accessible-mass reference.

Unlike the solver's triangular whitening, this uses the symmetric spectral
inverse square root of scaled K. Accessible mass comes from the range of M,
not the solver's complete eigenvector basis. No artificial mass is introduced.
"""

from dataclasses import dataclass

import numpy as np

from fea_backend.errors import BackendError
from fea_backend.solvers.native.elements import Array


@dataclass(frozen=True)
class ModalReference:
    eigenvalues: Array
    accessible_mass: Array


def modal_reference(K: Array, M: Array, excitation: Array) -> ModalReference:
    """K/M are already congruently reduced; excitation is T.T M influence."""
    n = len(K)
    if (
        K.shape != (n, n)
        or M.shape != K.shape
        or excitation.shape != (n, 3)
        or not 0 < n <= 1200
        or not all(np.isfinite(v).all() for v in (K, M, excitation))
    ):
        raise BackendError("MODAL_QUALITY_MATRIX", "Invalid bounded modal reference matrices")
    if np.any(np.diag(K) <= 0) or np.any(np.diag(M) < 0):
        raise BackendError(
            "MODAL_QUALITY_MATRIX", "Nonpositive stiffness or negative mass diagonal"
        )
    scale = 1 / np.sqrt(np.diag(K))
    ks = K * np.outer(scale, scale)
    ms = M * np.outer(scale, scale)
    if any(not np.allclose(v, v.T, rtol=1e-12, atol=1e-14) for v in (ks, ms)):
        raise BackendError("MODAL_QUALITY_MATRIX", "Asymmetric modal reference matrices")
    values, axes = np.linalg.eigh((ks + ks.T) / 2)
    if values[0] <= values[-1] * 1e-12:
        raise BackendError("MODAL_QUALITY_INSTABILITY", "Unstable or ill-conditioned stiffness")
    inverse_root = axes / np.sqrt(values)[None, :]
    reciprocal = inverse_root.T @ ms @ inverse_root
    mu = np.linalg.eigvalsh((reciprocal + reciprocal.T) / 2)
    threshold = max(float(mu[-1]), 1e-300) * n * 32 * np.finfo(float).eps
    if mu[0] < -threshold:
        raise BackendError("MODAL_QUALITY_MASS", "Mass matrix is not positive semidefinite")
    finite = mu[mu > threshold][::-1]

    # With SPD K, all finite modes span range(M). Thus the accessible mass is
    # b.T M^+ b. Diagonal scaling preserves small physical mass scales before
    # rank detection; zero-mass coordinates remain present in the K problem.
    active = np.flatnonzero(np.diag(M) > 0)
    if not len(active):
        raise BackendError("MODAL_QUALITY_MASS", "No accessible positive mass")
    diagonal = np.sqrt(np.diag(M)[active])
    normalized = M[np.ix_(active, active)] / np.outer(diagonal, diagonal)
    mv, basis = np.linalg.eigh((normalized + normalized.T) / 2)
    mass_threshold = max(float(mv[-1]), 1e-300) * len(active) * 32 * np.finfo(float).eps
    positive = mv > mass_threshold
    if mv[0] < -mass_threshold or np.count_nonzero(positive) != len(finite):
        raise BackendError(
            "MODAL_QUALITY_MASS_RANK", "Unresolved finite-frequency range or mass rank"
        )
    inactive = np.flatnonzero(np.diag(M) == 0)
    if len(inactive) and np.any(M[inactive] != 0):
        raise BackendError("MODAL_QUALITY_MASS", "Zero mass diagonal has nonzero coupling")
    rhs = excitation[active] / diagonal[:, None]
    projected = basis[:, positive].T @ rhs
    accessible = np.sum(projected**2 / mv[positive, None], axis=0)
    return ModalReference(1 / finite, accessible)
