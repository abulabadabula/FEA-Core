"""Pure trial constitutive updates: commit only after global equilibrium succeeds."""

from dataclasses import dataclass

import numpy as np

from fea_backend.domain.inelastic3d import BilinearHinge, J2Layer
from fea_backend.errors import BackendError
from fea_backend.solvers.native.elements import Array


@dataclass(frozen=True)
class HingeState:
    plastic_rotation: float = 0.0
    backstress: float = 0.0
    accumulated_rotation: float = 0.0


def hinge_trial(
    rotation: float, material: BilinearHinge, state: HingeState
) -> tuple[float, float, HingeState]:
    k, b = material.stiffness_nm_rad, material.hardening_ratio
    H = k * b / (1 - b)
    trial = k * (rotation - state.plastic_rotation)
    relative = trial - state.backstress
    excess = abs(relative) - material.yield_moment_nm
    # A committed yield point can lie a few ulps outside the surface. Treat
    # that roundoff as the elastic-sided tangent, so unloading does not start
    # with the plastic loading tangent. Finite plastic overstress is unchanged.
    yield_roundoff = 32 * np.finfo(float).eps * max(abs(trial), abs(state.backstress), material.yield_moment_nm, 1.0)
    if excess <= yield_roundoff:
        return trial, k, state
    increment = excess / (k + H)
    sign = float(np.sign(relative))
    return (
        trial - k * increment * sign,
        k * b,
        HingeState(
            state.plastic_rotation + increment * sign,
            state.backstress + H * increment * sign,
            state.accumulated_rotation + increment,
        ),
    )


@dataclass(frozen=True)
class J2State:
    plastic_strain: tuple[float, ...] = (0.0,) * 6
    equivalent_plastic_strain: float = 0.0
    strain_zz: float = 0.0


def elastic3d(E: float, nu: float) -> Array:
    G, lam = E / (2 * (1 + nu)), E * nu / ((1 + nu) * (1 - 2 * nu))
    C = np.zeros((6, 6))
    C[:3, :3] = lam
    C[:3, :3] += 2 * G * np.eye(3)
    C[3:, 3:] = G * np.eye(3)
    return C


def radial_trial(strain: Array, material: J2Layer, state: J2State) -> tuple[Array, Array, J2State]:
    C = elastic3d(material.E, material.nu)
    G = material.E / (2 * (1 + material.nu))
    stress = C @ (strain - np.asarray(state.plastic_strain))
    s = stress.copy()
    s[:3] -= np.mean(stress[:3])
    q = float(np.sqrt(1.5 * (s[:3] @ s[:3] + 2 * s[3:] @ s[3:])))
    f = q - material.yield_stress - material.hardening_pa * state.equivalent_plastic_strain
    yield_roundoff = 32 * np.finfo(float).eps * max(q, material.yield_stress,
        material.hardening_pa * state.equivalent_plastic_strain, 1.0)
    if f <= yield_roundoff:
        return (
            stress,
            C,
            J2State(state.plastic_strain, state.equivalent_plastic_strain, float(strain[2])),
        )
    dg = f / (3 * G + material.hardening_pa)
    n = s / q
    beta = 3 * G * dg / q
    volumetric = np.zeros((6, 6))
    volumetric[:3, :3] = material.E / (3 * (1 - 2 * material.nu))
    tangent = (
        C
        - beta * (C - volumetric)
        - 9 * G**2 * (1 / (3 * G + material.hardening_pa) - dg / q) * np.outer(n, n)
    )
    plastic = np.asarray(state.plastic_strain) + 1.5 * dg * n * np.array([1, 1, 1, 2, 2, 2])
    return (
        stress - beta * s,
        tangent,
        J2State(tuple(plastic), state.equivalent_plastic_strain + dg, float(strain[2])),
    )


def plane_stress_trial(
    strain: Array, material: J2Layer, state: J2State
) -> tuple[Array, Array, J2State]:
    if strain.shape != (3,) or not np.isfinite(strain).all():
        raise BackendError(
            "MATERIAL_STRAIN_INVALID", "Finite engineering plane strain vector required"
        )
    full = np.array([strain[0], strain[1], state.strain_zz, strain[2], 0.0, 0.0])
    active = [0, 1, 3]
    for _ in range(40):
        stress, C, updated = radial_trial(full, material, state)
        if abs(stress[2]) <= 1e-10 * max(material.yield_stress, np.linalg.norm(stress), 1.0):
            tangent = C[np.ix_(active, active)] - np.outer(C[active, 2], C[2, active]) / C[2, 2]
            return stress[active], tangent, updated
        if C[2, 2] <= 0:
            break
        full[2] -= stress[2] / C[2, 2]
    raise BackendError("PLANE_STRESS_NONCONVERGENCE", "Local J2 thickness solve did not converge")
