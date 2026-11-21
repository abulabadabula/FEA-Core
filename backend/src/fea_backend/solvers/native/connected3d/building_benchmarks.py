"""Explicit multistory static examples: analytical columns and a small frame/wall system."""

from typing import Any

from fea_backend.solvers.native.frame3d.verification import benchmark_model


def benchmark(mode: str = "frame-wall", mesh: int = 1) -> dict[str, Any]:
    if mode not in {"columns", "frame-wall", "rigid-gravity"} or mesh not in {1, 2, 4}:
        raise ValueError("Unknown building benchmark/mesh")
    doc = benchmark_model()
    corners = ((-2, 0), (2, 0)) if mode == "columns" else ((-3, -3), (3, -3), (3, 3), (-3, 3))
    doc["nodes"] = [
        dict(id=f"c{k}_{level}", coordinates=[x, y, level * 3])
        for level in range(4)
        for k, (x, y) in enumerate(corners)
    ]
    doc["elements"] = [
        dict(
            id=f"column{k}_{level}",
            kind="frame3d",
            section_id="sec:1",
            node_ids=[f"c{k}_{level - 1}", f"c{k}_{level}"],
        )
        for level in range(1, 4)
        for k in range(len(corners))
    ]
    doc["supports"] = [
        dict(node_id=f"c{k}_0", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"])
        for k in range(len(corners))
    ]
    doc["constraints"], doc["loads"] = [], []
    stories, piers = [], []
    floor_nodes = {level: [f"c{k}_{level}" for k in range(len(corners))] for level in range(1, 4)}
    if mode != "columns":
        doc["materials"][0].update(E=30e9, mass_density=2500)
        doc["sections"][0].update(A=0.09, Iy=0.000675, Iz=0.000675, J=0.00114)
        doc["sections"].append(
            dict(
                id="wallsec",
                kind="surface",
                material_id="mat:1",
                thickness=0.2,
                behavior="Shell-Thick",
            )
        )
        for level in range(1, 4):
            for k in range(4):
                doc["elements"].append(
                    dict(
                        id=f"beam{k}_{level}",
                        kind="frame3d",
                        section_id="sec:1",
                        node_ids=[f"c{k}_{level}", f"c{(k + 1) % 4}_{level}"],
                    )
                )
        for wall in ("X", "Y"):
            for iz in range(3 * mesh + 1):
                for ix in range(mesh + 1):
                    name = f"w{wall}{ix}_{iz}"
                    a, z = -1 + 2 * ix / mesh, 3 * iz / mesh
                    point = [a, -2, z] if wall == "X" else [-2, a, z]
                    doc["nodes"].append(dict(id=name, coordinates=point))
                    if iz == 0:
                        doc["supports"].append(
                            dict(
                                node_id=name,
                                fixed_dofs=["UX", "UY", "UZ", "RX" if wall == "X" else "RY", "RZ"],
                            )
                        )
                    elif iz % mesh == 0:
                        floor_nodes[iz // mesh].append(name)
            for level in range(1, 4):
                ids = []
                for iz in range((level - 1) * mesh, level * mesh):
                    for ix in range(mesh):
                        name = f"wall{wall}{ix}_{iz}"
                        ids.append(name)
                        doc["elements"].append(
                            dict(
                                id=name,
                                kind="surface",
                                formulation="Shell-Thick",
                                section_id="wallsec",
                                node_ids=[
                                    f"w{wall}{ix}_{iz}",
                                    f"w{wall}{ix + 1}_{iz}",
                                    f"w{wall}{ix + 1}_{iz + 1}",
                                    f"w{wall}{ix}_{iz + 1}",
                                ],
                            )
                        )
                piers.append(
                    dict(id=f"pier{wall}_{level}", story_id=f"story{level}", element_ids=ids)
                )
    for level in range(1, 4):
        doc["constraints"].append(
            dict(
                id=f"floor{level}",
                kind="Diaphragm",
                node_ids=floor_nodes[level],
                dofs=["UX", "UY"],
                diaphragm=dict(reference_node_id=f"c0_{level}"),
            )
        )
        stories.append(
            dict(
                id=f"story{level}",
                elevation=level * 3,
                reference_node_id=f"c0_{level}",
                diaphragm_id=f"floor{level}",
                drift_pairs=[
                    dict(
                        id=f"monitor{k}",
                        top_node_id=f"c{k}_{level}",
                        bottom_node_id=f"c{k}_{level - 1}",
                    )
                    for k in range(len(corners))
                ],
            )
        )
        for k in range(len(corners)):
            doc["loads"].append(
                dict(
                    id=f"load{k}_{level}",
                    kind="nodal",
                    pattern_id="pattern:1",
                    target_id=f"c{k}_{level}",
                    force=[
                        level * 1000 / len(corners),
                        0 if mode == "columns" else level * 300 / len(corners),
                        0,
                    ],
                    moment=[0, 0, 200 if mode != "columns" and level == 3 and k == 0 else 0],
                )
            )
    doc["building"] = dict(id="building", base_elevation=0, stories=stories, piers=piers)
    if mode == "rigid-gravity":
        doc["gravity"] = [0, 0, -9.81]
        doc["load_patterns"][0]["self_weight_multiplier"] = 1
        for e in doc["elements"]:
            if e["kind"] == "frame3d":
                e["end_geometry"] = dict(rigid_length_i=0.2, rigid_length_j=0.2)
        doc["loads"].append(
            dict(
                id="column-distributed",
                kind="uniform_frame",
                target_id="column0_2",
                pattern_id="pattern:1",
                coordinate_system="global",
                value=[50, 10, 0],
            )
        )
    return doc


def column_displacement(level: int) -> float:
    """Two identical continuous cantilevers under floor point forces (Euler-Bernoulli)."""
    return sum(
        j
        * 1000
        * min(level * 3, j * 3) ** 2
        * (3 * max(level * 3, j * 3) - min(level * 3, j * 3))
        / (12 * 200e9 * 4e-6)
        for j in range(1, 4)
    )
