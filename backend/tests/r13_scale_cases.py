"""Specified physical axial chain and independent closed-form expectations.

Length 3 m, EA=2e9 N, fixed total concentrated mass 240000 kg. Each free
station carries total_mass/count; its five nonaxial DOFs are physically fixed.
The reduced stiffness is EA/h times tridiag(-1,2,-1), with final diagonal 1.
Its eigenvectors sin(i*theta) satisfy the free end when
theta=(2*j-1)*pi/(2*count+1). No production solver supplies these expectations.
"""

import math

from fea_backend.solvers.native.frame3d.verification import benchmark_model

LENGTH = 3.0
EA = 200e9 * 0.01
TOTAL_MASS = 240000.0


def document(count):
    result = benchmark_model()
    result["nodes"] = [
        dict(id=f"n{i}", coordinates=[LENGTH * i / count, 0, 0]) for i in range(count + 1)
    ]
    result["elements"] = [
        dict(id=f"e{i}", kind="frame3d", node_ids=[f"n{i}", f"n{i + 1}"], section_id="sec:1")
        for i in range(count)
    ]
    result["supports"] = [dict(node_id="n0", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"])]
    result["supports"] += [
        dict(node_id=f"n{i}", fixed_dofs=["UY", "UZ", "RX", "RY", "RZ"])
        for i in range(1, count + 1)
    ]
    result["loads"][0].update(target_id=f"n{count}", force=[1000, 0, 0], moment=[0, 0, 0])
    return result


def mass(count):
    return dict(
        nodal=[dict(node_id=f"n{i}", mass_kg=TOTAL_MASS / count) for i in range(1, count + 1)]
    )


def expected(count, modes=3):
    nodal = TOTAL_MASS / count
    stiffness = EA * count / LENGTH
    result = []
    for j in range(1, modes + 1):
        theta = (2 * j - 1) * math.pi / (2 * count + 1)
        shape = [math.sin(i * theta) for i in range(1, count + 1)]
        pivot = max(shape, key=abs)
        shape = [v / pivot for v in shape]
        square = math.fsum(v * v for v in shape)
        total = math.fsum(shape)
        result.append(
            dict(
                frequency_hz=math.sqrt(4 * stiffness / nodal) * math.sin(theta / 2) / (2 * math.pi),
                continuum_frequency_hz=(2 * j - 1)
                / (4 * LENGTH)
                * math.sqrt(EA * LENGTH / TOTAL_MASS),
                shape=shape,
                modal_mass_kg=nodal * square,
                participation_x=total / square,
                effective_mass_x_kg=nodal * total * total / square,
            )
        )
    return result
