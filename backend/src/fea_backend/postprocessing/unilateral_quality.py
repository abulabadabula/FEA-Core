"""Independent nodal accumulation/axial compatibility checks on completed active-set output."""

from typing import Any

import numpy as np

from fea_backend.domain.serialization import contract_hash
from fea_backend.domain.unilateral import UnilateralInput
from fea_backend.domain.unilateral_results import CanonicalAxialQuality
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import check_cancel, source_hash


def verify_unilateral(definition: UnilateralInput, raw: dict, *, cancelled: Any = None) -> CanonicalAxialQuality:
    def refuse(message: str) -> None:
        raise BackendError("UNILATERAL_QUALITY_FAILED", message)
    if (raw.get("schema_version") != "fea-unilateral-result/1"
            or raw.get("kinematics") != "small_strain_axial_only"
            or raw.get("input_hash") != contract_hash(definition) or raw.get("runtime_source_hash") != source_hash()
            or raw.get("node_ids") != [n.id for n in definition.nodes]
            or raw.get("member_ids") != [m.id for m in definition.members]
            or [r.get("case_id") for r in raw.get("results", [])] != [c.id for c in definition.cases]):
        refuse("Axial input/source/case identities differ")
    lookup = {n.id: i for i, n in enumerate(definition.nodes)}
    fixed = np.asarray([n.restrained for n in definition.nodes], dtype=bool)
    free = np.flatnonzero(~fixed.ravel())
    if not 1 <= len(free) <= 300:
        refuse("Require between1 and300 explicit free translations")
    residuals = []
    for case, result in zip(definition.cases, raw["results"], strict=True):
        check_cancel(cancelled)
        u = np.asarray(result["displacements_m"], dtype=np.float64)
        actual_reactions = np.asarray(result["support_reactions_n"], dtype=np.float64)
        forces = np.asarray(result["member_forces_n"], dtype=np.float64)
        extensions = np.asarray(result["member_extensions_m"], dtype=np.float64)
        active = result["member_active"]
        if (u.shape != (len(definition.nodes), 3) or actual_reactions.shape != u.shape
                or forces.shape != (len(definition.members),) or extensions.shape != forces.shape
                or not all(np.isfinite(v).all() for v in (u, actual_reactions, forces, extensions))
                or len(active) != len(definition.members) or any(type(v) is not bool for v in active)
                or np.any(u[fixed] != 0)):
            refuse("Axial response dimensions/constraints are invalid")
        nodal = np.zeros_like(u)
        tangent = np.zeros((u.size, u.size))
        for i, member in enumerate(definition.members):
            check_cancel(cancelled)
            a, b = lookup[member.node_i], lookup[member.node_j]
            delta = np.asarray(definition.nodes[b].coordinates_m) - np.asarray(definition.nodes[a].coordinates_m)
            length = float(np.linalg.norm(delta))
            direction = delta / length
            extension = float(direction @ (u[b] - u[a]))
            force = member.axial_rigidity_n / length * extension if active[i] else 0.0
            if abs(extension - extensions[i]) > definition.extension_tolerance_m or abs(force - forces[i]) > definition.force_tolerance_n:
                refuse("Axial compatibility/force recovery failed")
            if member.behavior == "bilateral":
                if not active[i]:
                    refuse("Bilateral member was deactivated")
            else:
                sign = 1 if member.behavior == "tension_only" else -1
                signed = sign * extension
                if ((signed > definition.extension_tolerance_m and not active[i])
                        or (signed < -definition.extension_tolerance_m and active[i])
                        or sign * forces[i] < -definition.force_tolerance_n):
                    refuse("One-way force/state admissibility failed")
            nodal[a] -= force * direction
            nodal[b] += force * direction
            if active[i]:
                row = np.r_[-direction, direction]
                indices = [3 * a + d for d in range(3)] + [3 * b + d for d in range(3)]
                tangent[np.ix_(indices, indices)] += member.axial_rigidity_n / length * np.outer(row, row)
        for load in case.loads:
            nodal[lookup[load.node_id]] -= np.asarray(load.force_n)
        error = float(np.max(np.abs(nodal[~fixed])))
        if error > definition.force_tolerance_n:
            refuse("Free-node force equilibrium failed")
        if (np.any(actual_reactions[~fixed] != 0)
                or np.any(np.abs(actual_reactions[fixed] - nodal[fixed]) > definition.force_tolerance_n)):
            refuse("Support force recovery failed")
        reduced = tangent[np.ix_(free, free)]
        if np.any(np.diag(reduced) <= 0):
            refuse("Active network has an unrestrained free translation")
        scale = 1 / np.sqrt(np.diag(reduced))
        eigenvalues = np.linalg.eigvalsh(reduced * scale[:, None] * scale[None, :])
        if eigenvalues[0] <= eigenvalues[-1] / 1e12:
            refuse("Active tangent is singular or ill-conditioned")
        history = result["history"]
        if not history or len(history) > definition.max_iterations:
            refuse("Missing/bounded active-set history required")
        previous = [True] * len(active)
        visited = set()
        for iteration, record in enumerate(history):
            signature = tuple(record["trial_active"])
            if (record["iteration"] != iteration or record["trial_active"] != previous
                    or signature in visited or len(record["active"]) != len(active)
                    or any(type(v) is not bool for v in record["active"] + record["trial_active"])
                    or not np.isfinite(record["residual_n"]) or record["residual_n"] < 0):
                refuse("Active-set transition history differs")
            visited.add(signature)
            previous = record["active"]
        if previous != active or history[-1]["trial_active"] != active or history[-1]["residual_n"] > definition.force_tolerance_n:
            refuse("Final active set is not equilibrated and unchanged")
        residuals.append(error)
    check_cancel(cancelled)
    return CanonicalAxialQuality(case_residuals_n=tuple(residuals))
