"""Bounded experimental physical mass roots, collected during native assembly."""

from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.sparse import coo_matrix

from fea_backend.domain.advanced3d import MassContribution, MassDefinition
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import check_cancel, source_hash
from fea_backend.solvers.native.advanced3d.mass import MassAssembly, _assemble_mass
from fea_backend.solvers.native.elements import Array


@dataclass(frozen=True)
class MassFactorBlock:
    start: int
    stop: int
    contribution: MassContribution


@dataclass(frozen=True)
class MassFactorAssembly:
    mass: MassAssembly
    factor: Any
    blocks: tuple[MassFactorBlock, ...]
    runtime_source_hash: str
    matrix_relative_error: float


def assemble_mass_factor(
    model: AnalysisModel,
    definition: MassDefinition,
    *,
    max_columns: int = 2400,
    max_nnz: int = 200_000,
    cancelled: Any = None,
) -> MassFactorAssembly:
    """Collect local kinetic roots without factoring a global mass matrix.

    Experimental only; limits bound factor storage, not full assembly peak memory.
    Column intervals are associated with the original ordered mass contributions.
    """
    check_cancel(cancelled)
    n = len(model.dof_map.entries)
    if not 1 <= n <= 6000 or not 1 <= max_columns <= 2400 or not 1 <= max_nnz <= 200_000:
        raise BackendError("SPARSE_MASS_BUDGET", "Physical mass-factor budget exceeded")
    rows: list[int] = []
    columns: list[int] = []
    data: list[float] = []
    count, previous = 0, 0
    blocks: list[MassFactorBlock] = []

    def root(indices: list[int], values: Array) -> None:
        nonlocal count
        check_cancel(cancelled)
        if not np.isfinite(values).all():
            raise BackendError("SPARSE_MASS_INVALID", "Nonfinite physical mass root")
        i, j = np.nonzero(values)
        if not len(i):
            return
        if count + values.shape[1] > max_columns or len(data) + len(i) > max_nnz:
            raise BackendError("SPARSE_MASS_BUDGET", "Physical mass-factor storage exceeded")
        rows.extend(np.asarray(indices)[i].tolist())
        columns.extend((count + j).tolist())
        data.extend(values[i, j].tolist())
        count += values.shape[1]

    def recorded(contribution: MassContribution) -> None:
        nonlocal previous
        check_cancel(cancelled)
        blocks.append(MassFactorBlock(previous, count, contribution))
        previous = count

    mass = _assemble_mass(model, definition, root=root, recorded=recorded)
    check_cancel(cancelled)
    F = coo_matrix((data, (rows, columns)), shape=(n, count)).tocsc()
    F.sum_duplicates()
    F.eliminate_zeros()
    # Agreement is independent of future reduction and selected eigenpairs.
    delta = F @ F.T - mass.matrix
    numerator = float(np.max(np.abs(delta.data))) if delta.nnz else 0.0
    denominator = max(float(np.max(np.abs(mass.matrix.data))), 1e-300)
    error = numerator / denominator
    if not np.isfinite(error) or error > 1e-12 or previous != count:
        raise BackendError("SPARSE_MASS_FACTOR_MISMATCH", "Physical roots disagree with mass")
    check_cancel(cancelled)
    return MassFactorAssembly(mass, F, tuple(blocks), source_hash(), error)
