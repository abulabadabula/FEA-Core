"""Synthetic SI load-transfer references, independent of connection inspection and kernels."""


def planar():
    return dict(
        schema_version="fea-model/1.0",
        dimension=2,
        coordinate_system=dict(plane="XY", up_axis="Y"),
        nodes=[dict(id="a", coordinates=[0, 0, 0]), dict(id="b", coordinates=[1, 0, 0])],
        materials=[dict(id="m", E=1000, nu=0)],
        sections=[dict(id="f", kind="frame2d", material_id="m", A=1, Iz=1)],
        elements=[dict(id="frame", kind="frame2d", node_ids=["a", "b"], section_id="f")],
        supports=[dict(node_id="a", fixed_dofs=["UX", "UY", "RZ"])],
        load_patterns=[dict(id="p", name="Synthetic", self_weight_multiplier=0)],
        loads=[],
        load_cases=[dict(id="c", kind="linear_static", patterns=[dict(pattern_id="p", factor=1)])],
    )


def nodal(target, force=(0, 0, 0), moment=(0, 0, 0)):
    return dict(
        id="load",
        kind="nodal",
        pattern_id="p",
        target_id=target,
        force=list(force),
        moment=list(moment),
    )


def frame_truss(moment=False):
    m = planar()
    m["sections"].append(dict(id="t", kind="truss2d", material_id="m", A=2))
    m["elements"].append(dict(id="truss", kind="truss2d", node_ids=["a", "b"], section_id="t"))
    m["loads"] = [nodal("b", moment=(0, 0, 100)) if moment else nodal("b", force=(300, 0, 0))]
    return m


def member_plane(kind="frame2d"):
    m = planar()
    m["nodes"].append(dict(id="end", coordinates=[0, 1, 0]))
    m["sections"].append(
        dict(id="s", kind="surface", material_id="m", thickness=2, behavior="plane-stress")
    )
    m["elements"].append(
        dict(
            id="plane",
            kind="surface",
            formulation="plane-stress",
            node_ids=["a", "b", "end"],
            section_id="s",
        )
    )
    m["supports"] += [
        dict(node_id="b", fixed_dofs=["UY", "RZ"]),
        dict(node_id="end", fixed_dofs=["UX", "UY"]),
    ]
    if kind == "truss2d":
        m["sections"][0] = dict(id="f", kind="truss2d", material_id="m", A=1)
        m["elements"][0].update(kind="truss2d")
        m["supports"][0]["fixed_dofs"] = ["UX", "UY"]
        m["supports"][1]["fixed_dofs"] = ["UY"]
    m["loads"] = [nodal("b", force=(300, 0, 0))]
    return m


def spatial(bending=False):
    m = planar()
    m.update(dimension=3, coordinate_system=dict(plane="XYZ", up_axis="Z"))
    m["nodes"].append(dict(id="end", coordinates=[2, 0, 0]))
    m["materials"][0]["mass_density"] = 1
    m["sections"] = [dict(id="f", kind="frame3d", material_id="m", A=1, Iy=1, Iz=1, J=1)]
    m["elements"] = [
        dict(id="frame1", kind="frame3d", node_ids=["a", "b"], section_id="f"),
        dict(id="frame2", kind="frame3d", node_ids=["b", "end"], section_id="f"),
    ]
    m["supports"][0]["fixed_dofs"] = ["UX", "UY", "UZ", "RX", "RY", "RZ"]
    m["loads"] = [nodal("end", force=(0, -100, 0) if bending else (100, 0, 0))]
    return m


def coincident():
    m = planar()
    m["nodes"] += [dict(id="a2", coordinates=[0, 0, 0]), dict(id="b2", coordinates=[1, 0, 0])]
    m["elements"].append(dict(id="frame2", kind="frame2d", node_ids=["a2", "b2"], section_id="f"))
    m["supports"].append(dict(node_id="a2", fixed_dofs=["UX", "UY", "RZ"]))
    m["loads"] = [nodal("b", force=(0, -100, 0))]
    return m


def mechanism():
    m = planar()
    m["nodes"].append(dict(id="end", coordinates=[2, 0, 0]))
    m["elements"][0]["releases_j"] = ["RZ"]
    m["elements"].append(
        dict(id="frame2", kind="frame2d", node_ids=["b", "end"], section_id="f", releases_i=["RZ"])
    )
    m["loads"] = [nodal("end", force=(0, -100, 0))]
    return m


def unsupported_surface():
    m = spatial()
    m["nodes"] += [dict(id="d", coordinates=[1, 1, 0]), dict(id="e", coordinates=[0, 1, 0])]
    m["sections"].append(
        dict(id="shell", kind="surface", material_id="m", thickness=0.1, behavior="Shell-Thin")
    )
    m["elements"].append(
        dict(
            id="shell-element",
            kind="surface",
            formulation="Shell-Thin",
            node_ids=["a", "b", "d", "e"],
            section_id="shell",
        )
    )
    return m


def benchmarks():
    # Each expected value follows axial stiffness, EB cantilever equations, or a CST patch.
    yield (
        "frame-truss-axial",
        frame_truss(),
        "native-2d",
        [("b", "UX", 0.1)],
        [("frame", 100), ("truss", 200)],
    )
    yield (
        "frame-truss-moment",
        frame_truss(True),
        "native-2d",
        [("b", "UY", 0.05), ("b", "RZ", 0.1)],
        [("truss", 0)],
    )
    yield (
        "frame-plane-axial",
        member_plane(),
        "native-plane-2d",
        [("b", "UX", 0.15)],
        [("frame", 150)],
    )
    yield (
        "truss-plane-axial",
        member_plane("truss2d"),
        "native-plane-2d",
        [("b", "UX", 0.15)],
        [("frame", 150)],
    )
    yield (
        "spatial-chain-axial",
        spatial(),
        "native-3d",
        [("b", "UX", 0.1), ("end", "UX", 0.2)],
        [("frame1", 100), ("frame2", 100)],
    )
    yield (
        "spatial-chain-bending",
        spatial(True),
        "native-3d",
        [("b", "UY", -1 / 12), ("b", "RZ", -0.15), ("end", "UY", -4 / 15), ("end", "RZ", -0.2)],
        [],
    )
    yield (
        "distinct-coincident",
        coincident(),
        "native-2d",
        [("b", "UY", -1 / 30), ("b2", "UY", 0)],
        [],
    )
