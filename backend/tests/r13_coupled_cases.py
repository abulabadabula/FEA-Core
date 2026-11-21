"""Physical parallel chains and independent symmetric/antisymmetric modal branches."""

import math

import numpy as np

from fea_backend.solvers.native.frame3d.verification import benchmark_model

LENGTH, EA, TOTAL_MASS = 3.0, 2e9, 240000.0
E, INERTIA, SPACING = 200e9, 8e-6, 1.0


def document(count, coupled):
    result = benchmark_model()
    result["sections"][0].update(Iy=INERTIA, Iz=INERTIA)
    result["nodes"] = [
        dict(id=f"{side}{i}", coordinates=[LENGTH * i / count, y, 0])
        for side, y in [("a", 0), ("b", SPACING)]
        for i in range(count + 1)
    ]
    result["elements"] = [
        dict(
            id=f"{side}:e{i}",
            kind="frame3d",
            node_ids=[f"{side}{i}", f"{side}{i + 1}"],
            section_id="sec:1",
        )
        for side in ["a", "b"]
        for i in range(count)
    ]
    if coupled:
        result["elements"] += [
            dict(id=f"cross:{i}", kind="frame3d", node_ids=[f"a{i}", f"b{i}"], section_id="sec:1")
            for i in range(1, count + 1)
        ]
    result["supports"] = [
        dict(
            node_id=f"{side}{i}",
            fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"]
            if i == 0
            else ["UY", "UZ", "RX", "RY", "RZ"],
        )
        for side in ["a", "b"]
        for i in range(count + 1)
    ]
    result["loads"][0].update(target_id=f"a{count}", force=[1000, 0, 0], moment=[0, 0, 0])
    return result


def mass(count):
    return dict(
        nodal=[
            dict(node_id=f"{side}{i}", mass_kg=TOTAL_MASS / (2 * count))
            for side in ["a", "b"]
            for i in range(1, count + 1)
        ]
    )


def groups(count, coupled, modes=4):
    m, k = TOTAL_MASS / (2 * count), EA * count / LENGTH
    cross = 12 * E * INERTIA / SPACING**3 if coupled else 0
    branches = []
    for j in range(1, count + 1):
        theta = (2 * j - 1) * math.pi / (2 * count + 1)
        q = np.array([math.sin(i * theta) for i in range(1, count + 1)])
        q /= np.linalg.norm(q)
        lam = 4 * k / m * math.sin(theta / 2) ** 2
        for sign in [1, -1]:
            vector = np.concatenate([q, sign * q]) / math.sqrt(2)
            branches.append(
                dict(eigenvalue=lam + (0 if sign == 1 else 2 * cross / m), vector=vector)
            )
    branches.sort(key=lambda v: v["eigenvalue"])
    result = []
    for branch in branches:
        if result and abs(branch["eigenvalue"] / result[-1]["eigenvalue"] - 1) < 1e-12:
            result[-1]["basis"].append(branch["vector"])
        else:
            result.append(dict(eigenvalue=branch["eigenvalue"], basis=[branch["vector"]]))
    selected, used = [], 0
    for group in result:
        if used >= modes:
            break
        selected.append(group)
        used += len(group["basis"])
    assert used == modes, "Requested analytic group is truncated"
    return selected


def check_modes(count, coupled, summaries, rows_by_mode):
    """Scalar mass checks and both directions of orthogonal subspace projection."""
    m = TOTAL_MASS / (2 * count)
    selected = groups(count, coupled, len(summaries))
    errors, frequency_errors, effective_errors = [], [], []
    offset = 0
    for group in selected:
        basis = np.column_stack(group["basis"])
        columns, effective = [], 0.0
        for mode in summaries[offset : offset + basis.shape[1]]:
            rows = rows_by_mode[mode.mode_id]
            values = {(row["node_id"], row["dof"]): row["amplitude"] for row in rows}
            vector = np.array(
                [values[(f"{side}{i}", "UX")] for side in ["a", "b"] for i in range(1, count + 1)]
            )
            norm2 = float(vector @ vector)
            assert abs(mode.modal_mass_kg / (m * norm2) - 1) < 1e-8
            gamma = float(vector.sum()) / norm2
            assert abs(mode.participation_xyz[0] - gamma) < 1e-8 * math.sqrt(
                TOTAL_MASS / mode.modal_mass_kg
            )
            assert (
                abs(mode.effective_mass_xyz_kg[0] - m * float(vector.sum()) ** 2 / norm2)
                < 1e-8 * TOTAL_MASS
            )
            assert all(
                abs(v) < 1e-12
                for (node, dof), v in values.items()
                if dof != "UX" or node in ["a0", "b0"]
            )
            frequency_errors.append(abs(mode.eigenvalue_rad2_s2 / group["eigenvalue"] - 1))
            columns.append(vector / math.sqrt(norm2))
            effective += mode.effective_mass_xyz_kg[0]
        actual = np.column_stack(columns)
        error = max(
            float(np.linalg.norm(actual - basis @ (basis.T @ actual), ord=2)),
            float(np.linalg.norm(basis - actual @ (actual.T @ basis), ord=2)),
            float(np.linalg.norm(actual.T @ actual - np.eye(actual.shape[1]), ord=2)),
        )
        target = m * float(np.sum(np.sum(basis, axis=0) ** 2))
        effective_errors.append(abs(effective - target) / TOTAL_MASS)
        errors.append(error)
        offset += basis.shape[1]
    assert max(errors) < 1e-8 and max(frequency_errors) < 1e-8 and max(effective_errors) < 1e-8
    return dict(
        subspace_errors=errors,
        eigenvalue_relative_errors=frequency_errors,
        group_effective_mass_relative_errors=effective_errors,
    )
