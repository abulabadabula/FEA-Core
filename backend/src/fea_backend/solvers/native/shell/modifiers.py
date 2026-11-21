"""Positive energy-preserving per-component shell constitutive reductions."""

from dataclasses import replace

import numpy as np

from fea_backend.domain.models import SurfaceStiffnessModifiers
from fea_backend.solvers.native.shell import formulations
from fea_backend.solvers.native.shell.elements import ShellElement


def apply(data: ShellElement, factors: SurfaceStiffnessModifiers) -> ShellElement:
    membrane = np.sqrt([factors.membrane_x, factors.membrane_y, factors.membrane_xy])
    bending = np.sqrt([factors.bending_x, factors.bending_y, factors.bending_xy])
    A = data.membrane * membrane[:, None] * membrane[None, :]
    B = data.bending * bending[:, None] * bending[None, :]
    S = data.shear * np.array([factors.shear_xz, factors.shear_yz])[:, None]
    K = np.zeros_like(data.stiffness)
    for x, y, w in formulations.samples(data):
        _, m, b, s = formulations.operators(data, x, y)
        K += (m.T @ A @ m + b.T @ B @ b + s.T @ S @ s) * formulations.integration_measure(
            data, x, y, w
        )
    return replace(data, membrane=A, bending=B, shear=S, stiffness=(K + K.T) / 2)
