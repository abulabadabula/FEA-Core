"""Explicit synthetic two-storey wall; no engineering defaults or external FE oracle."""

from fea_backend.solvers.native.shell.verification import surface_benchmark


def wall_piers(holes=True):
    value = surface_benchmark("Shell-Thick")
    value["nodes"] = [
        dict(id=f"n{i}", coordinates=p)
        for i, p in enumerate(((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1), (1, 0, 2), (0, 0, 2)))
    ]
    value["elements"] = [
        dict(
            id="wall0",
            kind="surface",
            formulation="Shell-Thick",
            section_id="section",
            node_ids=["n0", "n1", "n2", "n3"],
        ),
        dict(
            id="wall1",
            kind="surface",
            formulation="Shell-Thick",
            section_id="section",
            node_ids=["n3", "n2", "n4", "n5"],
        ),
    ]
    if holes:
        value["elements"][0]["openings"] = [
            dict(id="window", u_min_m=0.2, u_max_m=0.6, v_min_m=0.3, v_max_m=0.7)
        ]
    value["supports"] = [
        dict(node_id=n, fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"]) for n in ("n0", "n1")
    ]
    value["constraints"] = []
    stories = []
    for index, (top, bottom, other) in enumerate((("n3", "n0", "n2"), ("n5", "n3", "n4")), 1):
        value["constraints"].append(
            dict(
                id=f"floor{index}",
                kind="Diaphragm",
                node_ids=[top, other],
                dofs=["UX", "UY"],
                diaphragm=dict(reference_node_id=top),
            )
        )
        stories.append(
            dict(
                id=f"story{index}",
                elevation=float(index),
                reference_node_id=top,
                diaphragm_id=f"floor{index}",
                drift_pairs=[dict(id=f"monitor{index}", top_node_id=top, bottom_node_id=bottom)],
            )
        )
    value["building"] = dict(
        id="building",
        base_elevation=0.0,
        stories=stories,
        piers=[
            dict(id=f"pier{i + 1}", story_id=f"story{i + 1}", element_ids=[f"wall{i}"])
            for i in range(2)
        ],
    )
    value["loads"] = [
        dict(
            id=f"pressure{i}",
            kind="normal_pressure",
            pattern_id="pattern",
            target_id=f"wall{i}",
            coordinate_system="local",
            pressure=100.0,
        )
        for i in range(2)
    ]
    value["groups"] = [
        dict(id="selection", name="original mixed selection", entity_ids=["wall0", "n0"])
    ]
    return value
