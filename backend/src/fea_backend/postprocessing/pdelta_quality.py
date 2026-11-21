"""Reassemble equilibrium/recovery from final displacements; never trust solver metrics alone."""

from typing import Any

import numpy as np
from scipy.sparse import coo_matrix

from fea_backend.domain.advanced3d import PDeltaResult, PDeltaSettings
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.pdelta_task import PDeltaQuality
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import (
    check_cancel, constraint_actions, dependency, projection, solve_spd,
)
from fea_backend.solvers.native.advanced3d.pdelta import condense_initial_force, geometric_stiffness
from fea_backend.solvers.native.advanced3d.responses import responses
from fea_backend.solvers.native.shell.kernel import assemble


def verify_pdelta(model: AnalysisModel, settings: PDeltaSettings, results: tuple[PDeltaResult, ...],
                  *, cancelled: Any = None) -> PDeltaQuality:
    """Shared element/matrix helpers; independent analytical references remain required in qualification."""
    if tuple(r.case_id for r in results) != settings.case_ids:
        raise BackendError("PDELTA_QUALITY_FAILED", "Result case order differs")
    T = projection(model, settings.max_reduced_dofs)
    errors = []
    for result in results:
        check_cancel(cancelled)
        if result.settings != settings or result.dependency_hash != dependency(model, settings, result.case_id):
            raise BackendError("PDELTA_QUALITY_FAILED", "Result dependency differs")
        u = np.asarray(result.displacements, dtype=np.float64)[:, None]
        if u.shape != (len(model.dof_map.entries), 1) or not np.isfinite(u).all():
            raise BackendError("PDELTA_QUALITY_FAILED", "Invalid physical displacement vector")
        # Homogeneous reduction: each representative recovers its generalized coordinate.
        assert model.spatial_reduction is not None
        q = u[list(model.spatial_reduction.representatives)]
        if not np.allclose(T @ q, u, rtol=0, atol=settings.displacement_tolerance * max(float(np.max(np.abs(u))), 1e-12)):
            raise BackendError("PDELTA_QUALITY_FAILED", "Displacement violates frozen constraints")
        _, elastic_load, _, _, beams = assemble(model, (result.case_id,), False)
        load = elastic_load.copy()
        for beam in beams:
            load[list(beam.indices)] -= beam.transform.T @ beam.condensation.loads(beam.load)
        rows, columns, entries = [], [], []
        actions = {}
        for beam in beams:
            check_cancel(cancelled)
            indices = list(beam.indices)
            local = beam.transform @ u[indices]
            length = beam.segment.end - beam.segment.start
            mean = beam.rigidities[0] * (local[6, 0] - local[0, 0]) / length
            axial_load = beam.q[0, 0]
            kg = geometric_stiffness(length, mean + axial_load * length / 2, mean - axial_load * length / 2)
            condensed = condense_initial_force(beam.condensation.original + kg, beam.condensation.released)
            block = beam.transform.T @ condensed.stiffness @ beam.transform
            rows.extend(np.repeat(indices, 12).tolist())
            columns.extend(np.tile(indices, 12).tolist())
            entries.extend(block.ravel().tolist())
            load[indices] += beam.transform.T @ condensed.loads(beam.load)
            recovered = condensed.recover(local, beam.load)
            actions[beam.segment.parent.analysis_id] = condensed.original @ recovered - beam.load
        K = coo_matrix((entries, (rows, columns)), shape=(len(u), len(u))).tocsr()
        residual = K @ u - load
        reduced = T.T @ residual
        scale = max(float(np.linalg.norm(T.T @ load)), float(np.linalg.norm(T.T @ K @ u)), 1e-300)
        error = float(np.linalg.norm(reduced)) / scale
        if not np.isfinite(error) or error > settings.residual_tolerance:
            raise BackendError("PDELTA_QUALITY_FAILED", "Reassembled equilibrium failed")
        solve_spd((T.T @ K @ T).toarray(), np.zeros(T.shape[1]))
        support, constraint = constraint_actions(model, residual)
        channels, values = responses(model, u, residual, beam_actions=actions)
        if result.channels != channels:
            raise BackendError("PDELTA_QUALITY_FAILED", "Recovered channel mapping differs")
        for actual, expected in ((result.support_reactions, support[:, 0]),
                                 (result.constraint_actions, constraint[:, 0]), (result.values, values[:, 0])):
            actual = np.asarray(actual)
            if actual.shape != expected.shape or not np.isfinite(actual).all() or not np.allclose(actual, expected, rtol=1e-9, atol=1e-10):
                raise BackendError("PDELTA_QUALITY_FAILED", "Recovered actions differ")
        history = result.history
        if not history or len(history) > settings.load_steps * settings.max_iterations:
            raise BackendError("PDELTA_QUALITY_FAILED", "Missing/bounded convergence history required")
        cursor = 0
        for step in range(1, settings.load_steps + 1):
            group = []
            while cursor < len(history) and history[cursor].step == step:
                group.append(history[cursor]); cursor += 1
            if (not group or len(group) > settings.max_iterations
                    or any(r.iteration != i + 1 or r.load_factor != step / settings.load_steps for i, r in enumerate(group))
                    or group[-1].displacement_change > settings.displacement_tolerance
                    or group[-1].residual_relative > settings.residual_tolerance):
                raise BackendError("PDELTA_QUALITY_FAILED", "A load step lacks dual convergence")
        if cursor != len(history):
            raise BackendError("PDELTA_QUALITY_FAILED", "Unexpected convergence history steps")
        errors.append(error)
    check_cancel(cancelled)
    return PDeltaQuality(case_residuals=tuple(errors))
