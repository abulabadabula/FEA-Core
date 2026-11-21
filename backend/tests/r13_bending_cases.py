"""Independent point-load flexibility oracle for massless-rotation cantilevers."""

import numpy as np
import pytest

from fea_backend.solvers.native.frame3d.verification import benchmark_model

LENGTH, EI, TOTAL_MASS = 3.0, 200e9 * 8e-6, 240000.0


def document(count):
    result = benchmark_model()
    result["nodes"] = [
        dict(id=f"n{i}", coordinates=[LENGTH * i / count, 0, 0]) for i in range(count + 1)
    ]
    result["elements"] = [
        dict(id=f"e{i}", kind="frame3d", node_ids=[f"n{i}", f"n{i + 1}"], section_id="sec:1")
        for i in range(count)
    ]
    result["supports"] = [
        dict(
            node_id=f"n{i}",
            fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"] if i == 0 else ["UX", "UZ", "RX", "RY"],
        )
        for i in range(count + 1)
    ]
    result["loads"][0]["target_id"] = f"n{count}"
    return result


def mass(count):
    return dict(
        nodal=[dict(node_id=f"n{i}", mass_kg=TOTAL_MASS / count) for i in range(1, count + 1)]
    )


def oracle(count, modes=3):
    # Integrate M_i(x) M_j(x)/EI for point loads; no FE assembly/condensation.
    x = LENGTH * np.arange(1, count + 1) / count
    a, b = np.minimum(x[:, None], x), np.maximum(x[:, None], x)
    flexibility = a**2 * (3 * b - a) / (6 * EI)
    slope = np.where(x[:, None] <= x, x[:, None] * (2 * x - x[:, None]), x**2) / (2 * EI)
    mu, translations = np.linalg.eigh((TOTAL_MASS / count) * flexibility)
    selected = np.argsort(mu)[::-1][:modes]
    values, translations = 1 / mu[selected], translations[:, selected]
    rotations = slope @ ((TOTAL_MASS / count) * translations * values)
    return values, translations, rotations


def check_modes(count, summaries, rows_by_mode):
    values, translations, rotations = oracle(count, len(summaries))
    errors, shape_errors, rotation_errors = [], [], []
    station_mass = TOTAL_MASS / count
    for index, summary in enumerate(summaries):
        rows = rows_by_mode[summary.mode_id]
        actual = {(row["node_id"], row["dof"]): row["amplitude"] for row in rows}
        assert len(actual) == len(rows) == 6 * (count + 1)
        u, theta = translations[:, index], rotations[:, index]
        amplitude = u[np.argmax(abs(u))]
        u, theta = u / amplitude, theta / amplitude
        observed_u = np.array([actual[(f"n{i}", "UY")] for i in range(1, count + 1)])
        observed_theta = np.array([actual[(f"n{i}", "RZ")] for i in range(1, count + 1)])
        shape_errors.append(float(np.max(abs(observed_u - u))))
        rotation_errors.append(float(np.max(abs(observed_theta - theta))))
        errors.append(abs(summary.eigenvalue_rad2_s2 / values[index] - 1))
        assert shape_errors[-1] < 1e-8 and rotation_errors[-1] < 1e-8
        assert errors[-1] < 1e-8
        modal_mass = station_mass * (u @ u)
        participation = u.sum() / (u @ u)
        effective_mass = modal_mass * participation**2
        assert summary.modal_mass_kg == pytest.approx(modal_mass, rel=1e-8)
        assert summary.participation_xyz[1] == pytest.approx(participation, rel=1e-8)
        assert summary.effective_mass_xyz_kg[1] == pytest.approx(effective_mass, rel=1e-8)
        assert summary.participation_xyz[0] == summary.participation_xyz[2] == 0
        for (node, dof), value in actual.items():
            if node == "n0" or dof not in ("UY", "RZ"):
                assert value == 0
    return dict(
        eigenvalue_relative_errors=errors,
        translation_errors=shape_errors,
        rotation_errors=rotation_errors,
    )
