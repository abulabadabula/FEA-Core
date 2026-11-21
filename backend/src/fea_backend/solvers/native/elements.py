"""XY axes, counterclockwise theta=v'; dense matrices are element-sized only."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from fea_backend.errors import BackendError

Array = NDArray[np.float64]


def frame_stiffness(length: float, EA: float, EI: float) -> Array:
    if not np.isfinite([length, EA, EI]).all() or min(length, EA, EI) <= 0:
        raise BackendError("INPUT_INVALID", "Invalid frame length or rigidity")
    result = np.zeros((6, 6), dtype=np.float64)
    a = EA / length
    result[np.ix_([0, 3], [0, 3])] = [[a, -a], [-a, a]]
    L = length
    result[np.ix_([1, 2, 4, 5], [1, 2, 4, 5])] = (
        EI
        / L**3
        * np.array(
            [
                [12, 6 * L, -12, 6 * L],
                [6 * L, 4 * L * L, -6 * L, 2 * L * L],
                [-12, -6 * L, 12, -6 * L],
                [6 * L, 2 * L * L, -6 * L, 4 * L * L],
            ],
            dtype=np.float64,
        )
    )
    return result


def truss_stiffness(length: float, EA: float) -> Array:
    if not np.isfinite([length, EA]).all() or min(length, EA) <= 0:
        raise BackendError("INPUT_INVALID", "Invalid truss length or rigidity")
    result = np.zeros((4, 4), dtype=np.float64)
    result[np.ix_([0, 2], [0, 2])] = EA / length * np.array([[1, -1], [-1, 1]])
    return result


def transformation(c: float, s: float, frame: bool) -> Array:
    size = 3 if frame else 2
    rotation = np.eye(size, dtype=np.float64)
    rotation[:2, :2] = [[c, s], [-s, c]]
    result = np.zeros((2 * size, 2 * size), dtype=np.float64)
    result[:size, :size] = result[size:, size:] = rotation
    return result


def uniform_load(length: float, q: Array, frame: bool) -> Array:
    """q has shape (local x/y, case); corrected consistently when released."""
    if frame:
        return np.vstack(
            (
                q[0] * length / 2,
                q[1] * length / 2,
                q[1] * length**2 / 12,
                q[0] * length / 2,
                q[1] * length / 2,
                -q[1] * length**2 / 12,
            )
        )
    if np.any(q[1] != 0):
        raise BackendError(
            "UNSUPPORTED_FEATURE", "Transverse distributed truss load is unsupported"
        )
    return np.vstack(
        (q[0] * length / 2, np.zeros(q.shape[1]), q[0] * length / 2, np.zeros(q.shape[1]))
    )


@dataclass(frozen=True)
class Condensation:
    original: Array
    stiffness: Array
    retained: tuple[int, ...]
    released: tuple[int, ...]

    def loads(self, load: Array) -> Array:
        if not self.released:
            return load.copy()
        a, r = list(self.retained), list(self.released)
        result = np.zeros_like(load)
        result[a] = load[a] - self.original[np.ix_(a, r)] @ np.linalg.solve(
            self.original[np.ix_(r, r)], load[r]
        )
        return result

    def recover(self, displacement: Array, load: Array) -> Array:
        result = displacement.copy()
        if self.released:
            a, r = list(self.retained), list(self.released)
            result[r] = np.linalg.solve(
                self.original[np.ix_(r, r)], load[r] - self.original[np.ix_(r, a)] @ result[a]
            )
        return result


def condense(stiffness: Array, released: tuple[int, ...]) -> Condensation:
    if len(set(released)) != len(released) or any(r not in (2, 5) for r in released):
        raise BackendError("UNSUPPORTED_FEATURE", "Only distinct planar RZ releases are supported")
    a = tuple(i for i in range(stiffness.shape[0]) if i not in released)
    if not released:
        return Condensation(stiffness, stiffness.copy(), a, ())
    result = np.zeros_like(stiffness)
    aa, rr = list(a), list(released)
    try:
        result[np.ix_(aa, aa)] = stiffness[np.ix_(aa, aa)] - stiffness[np.ix_(aa, rr)] @ (
            np.linalg.solve(stiffness[np.ix_(rr, rr)], stiffness[np.ix_(rr, aa)])
        )
    except np.linalg.LinAlgError:
        raise BackendError("NUMERICAL_INSTABILITY", "Singular released element block") from None
    if set(released) == {2, 5}:
        # Exact Schur complement identity: two bending hinges leave axial stiffness only.
        # This avoids creating artificial bending stiffness from subtractive roundoff.
        bending = [1, 2, 4, 5]
        result[bending, :] = 0.0
        result[:, bending] = 0.0
    return Condensation(stiffness, result, a, released)


@dataclass(frozen=True)
class ElementResponse:
    local_displacements: Array
    end_forces: Array
    distributed: Array
    length: float
    EA: float
    EI: float | None
    kind: str
    original_stiffness: Array
    consistent_loads: Array
    effective_loads: Array


@dataclass(frozen=True)
class MemberSample:
    x: float
    axial_force: float
    shear_force: float
    bending_moment: float
    axial_displacement: float
    transverse_displacement: float


def sample_element(
    response: ElementResponse,
    case_index: int,
    stations: tuple[float, ...],
) -> tuple[MemberSample, ...]:
    if not stations or any(not np.isfinite(s) or not 0 <= s <= 1 for s in stations):
        raise BackendError("INPUT_INVALID", "Member stations must lie in [0,1]")
    if type(case_index) is not int or not 0 <= case_index < response.local_displacements.shape[1]:
        raise BackendError("INPUT_INVALID", "Member case index is invalid")
    L, EA = response.length, response.EA
    d, end = response.local_displacements[:, case_index], response.end_forces[:, case_index]
    qx, qy = response.distributed[:, case_index]
    values = []
    for t in stations:
        x = t * L
        j = 3 if response.kind == "frame2d" else 2
        u = (1 - t) * d[0] + t * d[j] + qx * x * (L - x) / (2 * EA)
        v = (1 - t) * d[1] + t * d[j + 1]
        shear, moment = 0.0, 0.0
        if response.EI is not None:
            v = (
                (1 - 3 * t * t + 2 * t**3) * d[1]
                + L * (t - 2 * t * t + t**3) * d[2]
                + (3 * t * t - 2 * t**3) * d[4]
                + L * (-t * t + t**3) * d[5]
                + qy * x * x * (L - x) ** 2 / (24 * response.EI)
            )
            shear = end[1] + qy * x
            moment = -end[2] + end[1] * x + qy * x * x / 2
        item = MemberSample(
            float(x), float(-end[0] - qx * x), float(shear), float(moment), float(u), float(v)
        )
        if not all(np.isfinite(v) for v in item.__dict__.values()):
            raise BackendError("NONFINITE_RESULT", "Member recovery produced non-finite values")
        values.append(item)
    return tuple(values)
