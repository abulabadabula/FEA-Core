"""Synthetic legacy-native inputs re-expressed as frontend source; no FE oracle calls."""

import copy
import json
import math
from pathlib import Path

import numpy as np

BACKEND = Path(__file__).resolve().parents[1]
FILES = {
    "floor": "native-connected/floor",
    "eccentric": "native-connected/eccentric",
    "body": "native-connected/wall",
    "modified": "native-effective/modified",
    "rigid-uniform": "native-effective/rigid-uniform",
    "columns": "native-building/columns",
    "building": "native-building/frame-wall",
}


def original(kind):
    value = json.loads((BACKEND / f"examples/{FILES[kind]}.json").read_bytes())
    if kind == "floor":
        # Load the x=2m edge away from the physical reference, producing genuine floor spin.
        value["loads"][0].update(target_id="t2", force=[1000.0, 500.0, 0.0])
    if kind == "body":
        for section in value["sections"]:
            if section["kind"] == "frame3d":
                section.update(
                    Ay=0.008, Az=0.008, shear_area_basis="effective_includes_shear_correction"
                )
        for element in value["elements"]:
            if element["kind"] == "frame3d":
                element.update(
                    formulation="timoshenko",
                    stiffness_modifiers=dict(
                        basis="R07 synthetic Body beam assumption",
                        bending_y=0.7,
                        bending_z=0.7,
                        shear_y=0.8,
                        shear_z=0.8,
                    ),
                )
    if kind == "rigid-uniform":
        value["gravity"] = [0.0, 0.0, -9.80665]
        value["load_patterns"][0]["self_weight_multiplier"] = 1.0
    if kind in ("columns", "building"):
        for s in value["sections"]:
            if s["kind"] == "frame3d":
                s.update(
                    Ay=s["A"] * 0.8,
                    Az=s["A"] * 0.8,
                    shear_area_basis="effective_includes_shear_correction",
                )
        for e in value["elements"]:
            if e["kind"] == "frame3d":
                e.update(
                    formulation="timoshenko",
                    stiffness_modifiers=dict(
                        basis="Synthetic R07 effective stiffness; not a design recommendation",
                        bending_y=0.7,
                        bending_z=0.7,
                        shear_y=0.8,
                        shear_z=0.8,
                    ),
                )
        if kind == "building":
            for e in value["elements"]:
                if e["kind"] == "surface":
                    e["stiffness_modifiers"] = dict(
                        basis="Synthetic R07 wall assumption",
                        membrane_x=0.8,
                        membrane_y=0.8,
                        membrane_xy=0.8,
                        bending_x=0.9,
                        bending_y=0.9,
                        bending_xy=0.9,
                    )
    return value


def document(kind):
    c = original(kind)
    nodes = {n["id"]: i + 1 for i, n in enumerate(c["nodes"])}
    constraints = {r["id"]: i + 1 for i, r in enumerate(c.get("constraints", []))}
    patterns = {p["id"]: i + 1 for i, p in enumerate(c["load_patterns"])}
    materials = {m["id"]: f"r07-material-{i + 1}" for i, m in enumerate(c["materials"])}
    frames = [e for e in c["elements"] if e["kind"] == "frame3d"]
    shells = [e for e in c["elements"] if e["kind"] == "surface"]
    element_ids = {
        e["id"]: f"{prefix}:{i + 1}"
        for prefix, items in (("frame", frames), ("shell", shells))
        for i, e in enumerate(items)
    }
    frame_sections = {
        s["id"]: f"r07-section-{i + 1}"
        for i, s in enumerate(c["sections"])
        if s["kind"] == "frame3d"
    }
    shell_sections = {s["id"]: i + 1 for i, s in enumerate(c["sections"]) if s["kind"] == "surface"}
    library = dict(
        materials=[
            dict(
                id=materials[m["id"]],
                name=f"R07 synthetic material {i + 1}",
                type="Steel",
                youngsModulus=m["E"] / 1e6,
                poissonRatio=m["nu"],
                density=m["mass_density"],
            )
            for i, m in enumerate(c["materials"])
        ],
        sections=[],
    )
    for s in c["sections"]:
        if s["kind"] != "frame3d":
            continue
        row = dict(
            id=frame_sections[s["id"]],
            name="R07 explicit synthetic beam",
            type="Custom",
            materialId=materials[s["material_id"]],
            area=s["A"] * 1e6,
            Ix=s["Iy"] * 1e12,
            Iy=s["Iz"] * 1e12,
            dimensions=dict(area=s["A"] * 1e6, Ix=s["Iy"] * 1e12, Iy=s["Iz"] * 1e12),
            torsion=dict(
                J=s["J"] * 1e12,
                unit="mm4",
                method="explicit",
                source="R07 explicit synthetic Saint-Venant J",
            ),
        )
        if "Ay" in s:
            row["shear"] = dict(
                Ay=s["Ay"] * 1e6,
                Az=s["Az"] * 1e6,
                unit="mm2",
                method="explicit",
                source="R07 explicitly prescribed synthetic effective areas",
                basis=s["shear_area_basis"],
            )
        library["sections"].append(row)
    supports = {s["node_id"]: s["fixed_dofs"] for s in c.get("supports", [])}
    model = dict(
        version=2,
        nodes=[
            dict(
                id=nodes[n["id"]],
                x=n["coordinates"][0],
                y=n["coordinates"][1],
                z=n["coordinates"][2],
                restraints=supports.get(n["id"], []),
            )
            for n in c["nodes"]
        ],
        frames=[],
        shells=[],
        shellSections=[
            dict(
                id=shell_sections[s["id"]],
                name="R07 synthetic wall",
                materialId=materials[s["material_id"]],
                thickness=s["thickness"],
                behavior=s["behavior"],
            )
            for s in c["sections"]
            if s["kind"] == "surface"
        ],
        constraints=[],
        groups=[],
        patterns=[
            dict(
                id=patterns[p["id"]],
                name=p["name"],
                type="Other",
                selfWeight=p["self_weight_multiplier"],
            )
            for p in c["load_patterns"]
        ],
        loads=[],
        massSources=[],
        functions=[],
        loadCases=[
            dict(
                id=i + 1,
                name="R07 static",
                type="Linear Static",
                patterns=[
                    dict(patternId=patterns[p["pattern_id"]], factor=p["factor"])
                    for p in case["patterns"]
                ],
            )
            for i, case in enumerate(c["load_cases"])
        ],
        combinations=[],
    )
    for i, e in enumerate(frames):
        row = dict(
            id=i + 1,
            nodes=[nodes[n] for n in e["node_ids"]],
            sectionId=frame_sections[e["section_id"]],
            rotation=math.degrees(e.get("rotation", 0)),
            releasesI=e.get("releases_i", []),
            releasesJ=e.get("releases_j", []),
            formulation=e.get("formulation", "euler_bernoulli"),
        )
        for a, b in (
            ("end_geometry", "endGeometry"),
            ("stiffness_modifiers", "stiffnessModifiers"),
        ):
            if a in e:
                row[b] = e[a]
        model["frames"].append(row)
    for i, e in enumerate(shells):
        row = dict(
            id=i + 1,
            nodes=[nodes[n] for n in e["node_ids"]],
            sectionId=str(shell_sections[e["section_id"]]),
        )
        if "stiffness_modifiers" in e:
            row["stiffnessModifiers"] = e["stiffness_modifiers"]
        model["shells"].append(row)
    for r in c.get("constraints", []):
        row = dict(
            id=constraints[r["id"]],
            name=r["id"],
            type=r["kind"],
            nodes=[nodes[n] for n in r["node_ids"]],
            dofs=r["dofs"],
        )
        if r["kind"] != "Equal":
            row["referenceNodeId"] = nodes[
                r["body" if r["kind"] == "Body" else "diaphragm"]["reference_node_id"]
            ]
        model["constraints"].append(row)
    for i, load in enumerate(c["loads"]):
        target = (
            f"node:{nodes[load['target_id']]}"
            if load["kind"] == "nodal"
            else element_ids[load["target_id"]]
        )
        vector = (
            load["force"] + load["moment"] if load["kind"] == "nodal" else load["value"] + [0, 0, 0]
        )
        model["loads"].append(
            dict(
                id=i + 1,
                patternId=patterns[load["pattern_id"]],
                target=target,
                values=[v / 1000 for v in vector],
            )
        )
    if c.get("gravity") is not None:
        model["gravity"] = c["gravity"]
    if c.get("building"):
        building = copy.deepcopy(c["building"])
        for s in building["stories"]:
            s["reference_node_id"] = f"node:{nodes[s['reference_node_id']]}"
            s["diaphragm_id"] = f"constraint:{constraints[s['diaphragm_id']]}"
            for p in s["drift_pairs"]:
                for key in ("top_node_id", "bottom_node_id"):
                    p[key] = f"node:{nodes[p[key]]}"
        for p in building.get("piers", []):
            p["element_ids"] = [element_ids[e] for e in p["element_ids"]]
        model["building"] = building
    return dict(model=model, library=library)


def floor_expected():
    """Independent three-coordinate rigid plate energy with cantilever condensed stiffness."""
    c = original("floor")
    r = c["constraints"][0]["diaphragm"]["reference_node_id"]
    points = {n["id"]: np.array(n["coordinates"], dtype=float) for n in c["nodes"]}
    k = np.zeros((3, 3))
    E = 200e9
    L = 3
    G = E / 2.6
    # Default vertical beam local y=global Y and local z=-global X.
    for e in c["elements"]:
        dx, dy, _ = points[e["node_ids"][1]] - points[r]
        a = np.array([[1, 0, -dy], [0, 1, dx]])
        k += a.T @ np.diag([3 * E * 4e-6 / L**3, 3 * E * 8e-6 / L**3]) @ a
    k[2, 2] += G * 1e-5 / L  # Only the explicit reference's physical RZ is tied to floor spin.
    return np.linalg.solve(k, np.array([1000.0, 500.0, 1000.0]))


def column_expected(level):
    x = level * 3.0
    E = 200e9
    G = E / 2.6
    value = 0.0
    for j in range(1, 4):
        a = j * 3.0
        P = j * 1000.0 / 2
        value += P * (x * x * (3 * a - x) if x <= a else a * a * (3 * x - a)) / (6 * E * 4e-6 * 0.7)
        value += P * min(x, a) / (G * 0.008 * 0.8)
    return value


if __name__ == "__main__":
    out = BACKEND / "examples/native-completion/R07"
    out.mkdir(exist_ok=True)
    for kind in FILES:
        (out / f"{kind}.json").write_text(
            json.dumps(document(kind), indent=2) + "\n", encoding="utf-8"
        )
