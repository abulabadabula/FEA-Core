"""Independent Timoshenko reference from complementary flexibility and virtual work.

No numerical element/solver imports or phi stiffness formula. Two section force
parameters determine exact end flexibility; quadrature reconstructs K and f.
"""

import numpy as np

from fea_backend.postprocessing.recovery import Array, MemberView


def reference(view: MemberView) -> tuple[Array, Array]:
    length = view.length
    K, f = np.zeros((12, 12)), np.zeros(12)
    nodes, weights = np.polynomial.legendre.leggauss(3)
    for slots, rigidity in (([0, 6], view.EA), ([3, 9], view.GJ)):
        gradient = np.array([-1.0, 1.0]) / length
        K[np.ix_(slots, slots)] = np.outer(gradient, gradient) * rigidity * length
    f[[0, 6]] = view.q[0] * length / 2
    assert view.GAy is not None and view.GAz is not None
    D = np.array([[-1.0, -length, 1.0, 0.0], [0.0, -1.0, 0.0, 1.0]])
    for slots, EI, GA, load, signs in (
        ([1, 5, 7, 11], view.EIz, view.GAy, view.q[1], np.array([1.0, 1.0, 1.0, 1.0])),
        ([2, 4, 8, 10], view.EIy, view.GAz, view.q[2], np.array([1.0, -1.0, 1.0, -1.0])),
    ):
        flexibility = np.zeros((2, 2))
        for node, weight in zip(nodes, weights, strict=True):
            x = (node + 1) * length / 2
            moment = np.array([length - x, 1.0])
            flexibility += (
                (np.outer(moment, moment) / EI + np.diag([1 / GA, 0.0])) * weight * length / 2
            )
        forces = np.linalg.solve(flexibility, D)
        K[np.ix_(slots, slots)] = (D.T @ forces) * signs[:, None] * signs[None, :]
        for node, weight in zip(nodes, weights, strict=True):
            x = (node + 1) * length / 2
            compliance = np.array([(length * x * x / 2 - x**3 / 6) / EI + x / GA, x * x / (2 * EI)])
            shape = np.array([1.0, x, 0.0, 0.0]) + compliance @ forces
            f[slots] += shape * signs * load * weight * length / 2
    return K, f
