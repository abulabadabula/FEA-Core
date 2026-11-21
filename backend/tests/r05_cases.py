"""Synthetic frontend beam inputs and independent elementary beam formulae, SI."""

import json
import math
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
L, E, A, IY, IZ, J, NU, RHO, GRAVITY = 3.0, 200e9, 0.01, 4e-6, 8e-6, 1e-5, 0.3, 7850.0, 9.80665
NAMES = {
    1: "AXIAL",
    2: "BEND_Y",
    3: "MOMENT_Z",
    4: "UDL_Y",
    5: "SELF_WEIGHT",
    6: "BEND_Z",
    7: "TORSION",
    8: "MOMENT_Y",
}


def source_profile(dimension):
    return "frontend-fea2d-v1" if dimension == 2 else "frontend-fea3d-workspace-v1"


def document(dimension, *, roll=0, scenario="base"):
    value = json.loads((BACKEND / f"examples/clients/cantilever-fea{dimension}d.json").read_bytes())
    model = value if dimension == 2 else value["model"]
    model["gravity"] = [0.0, -GRAVITY, 0.0] if dimension == 2 else [0.0, 0.0, -GRAVITY]
    if dimension == 2:
        model["frames"][0].update(E=E / 1000, A=A, I=IZ, massDensity=RHO)
        model["areas"] = []
        definitions = model["definitions"]
    else:
        definitions = model
        section = next(
            s for s in value["library"]["sections"] if s["id"] == model["frames"][0]["sectionId"]
        )
        material = next(
            m for m in value["library"]["materials"] if m["id"] == section["materialId"]
        )
        material.update(youngsModulus=E / 1e6, poissonRatio=NU, density=RHO)
        section.update(
            type="Custom",
            name="R05 synthetic uncoupled section",
            area=A * 1e6,
            Ix=IY * 1e12,
            Iy=IZ * 1e12,
            dimensions=dict(area=A * 1e6, Ix=IY * 1e12, Iy=IZ * 1e12),
            torsion=dict(
                J=J * 1e12,
                unit="mm4",
                method="explicit",
                source="Synthetic explicit Saint-Venant J for software verification",
            ),
        )
        model["frames"][0].update(rotation=roll, releasesI=[], releasesJ=[])
    identifiers = list(range(1, 6 if dimension == 2 else 9))
    definitions.update(
        patterns=[
            dict(id=i, name=NAMES[i], type="Other", selfWeight=1 if i == 5 else 0)
            for i in identifiers
        ],
        massSources=[],
        functions=[],
        loadCases=[
            dict(id=i, name=NAMES[i], type="Linear Static", patterns=[dict(patternId=i, factor=1)])
            for i in identifiers
        ],
        combinations=[
            dict(
                id=1,
                name="R05 affine static",
                method="Linear Add",
                cases=[dict(caseId=2, factor=0.4), dict(caseId=4, factor=0.6)],
            )
        ],
    )
    loads = {
        1: [1, 0, 0, 0, 0, 0],
        2: [0, -1, 0, 0, 0, 0],
        3: [0, 0, 0, 0, 0, 0.2],
        4: [0, -0.5, 0, 0, 0, 0],
        6: [0, 0, 1, 0, 0, 0],
        7: [0, 0, 0, 0.5, 0, 0],
        8: [0, 0, 0, 0, -0.3, 0],
    }
    model["loads"] = [
        dict(
            id=i,
            patternId=i,
            target="frame:1" if i == 4 else "node:2",
            values=loads[i] if dimension == 3 else [loads[i][0], loads[i][1], loads[i][5]],
        )
        for i in identifiers
        if i != 5
    ]
    if scenario == "release":
        definitions["patterns"] = [p for p in definitions["patterns"] if p["id"] == 4]
        definitions["loadCases"] = [c for c in definitions["loadCases"] if c["id"] == 4]
        definitions["combinations"] = []
        model["loads"] = [load for load in model["loads"] if load["patternId"] == 4]
        model["frames"][0].update(releasesI=["RZ"], releasesJ=["RZ"])
        model["nodes"][1]["restraints"] = (
            dict(ux=True, uy=True, rz=True)
            if dimension == 2
            else ["UX", "UY", "UZ", "RX", "RY", "RZ"]
        )
    elif scenario == "mechanism":
        model["frames"][0]["releasesI"] = ["RZ"]
    return value


def tip(dimension, case, *, roll=0, baseline=0):
    """Integrals of EA/GJ and EB curvature for a prismatic cantilever, no FE calls."""
    if case == "combination:1":
        first, second = tip(dimension, "case:2", roll=roll), tip(dimension, "case:4", roll=roll)
        answer = [0.4 * x + 0.6 * y for x, y in zip(first, second, strict=True)]
        answer[1] += baseline
        return answer
    key = int(case.split(":")[1])
    fx, fy, fz, mx, my, mz = {
        1: (1000, 0, 0, 0, 0, 0),
        2: (0, -1000, 0, 0, 0, 0),
        3: (0, 0, 0, 0, 0, 200),
        4: (0, 0, 0, 0, 0, 0),
        5: (0, 0, 0, 0, 0, 0),
        6: (0, 0, 1000, 0, 0, 0),
        7: (0, 0, 0, 500, 0, 0),
        8: (0, 0, 0, 0, -300, 0),
    }[key]
    qx, qy, qz = (0, -500, 0) if key == 4 else (0, 0, 0)
    if key == 5:
        qy, qz = (-RHO * A * GRAVITY, 0) if dimension == 2 else (0, -RHO * A * GRAVITY)
    c, s = math.cos(math.radians(roll)), math.sin(math.radians(roll))
    fy, fz, my, mz, qy, qz = (
        c * fy + s * fz,
        -s * fy + c * fz,
        c * my + s * mz,
        -s * my + c * mz,
        c * qy + s * qz,
        -s * qy + c * qz,
    )
    u = fx * L / (E * A) + qx * L**2 / (2 * E * A)
    v = fy * L**3 / (3 * E * IZ) + mz * L**2 / (2 * E * IZ) + qy * L**4 / (8 * E * IZ)
    w = fz * L**3 / (3 * E * IY) - my * L**2 / (2 * E * IY) + qz * L**4 / (8 * E * IY)
    rx = mx * L / ((E / (2 * (1 + NU))) * J)
    ry = -fz * L**2 / (2 * E * IY) + my * L / (E * IY) - qz * L**3 / (6 * E * IY)
    rz = fy * L**2 / (2 * E * IZ) + mz * L / (E * IZ) + qy * L**3 / (6 * E * IZ)
    return [u, c * v - s * w + baseline, s * v + c * w, rx, c * ry - s * rz, s * ry + c * rz]


def write_fixtures():
    out = BACKEND / "examples/native-completion/R05"
    out.mkdir(exist_ok=True)
    expected = {}
    for dimension in (2, 3):
        for scenario in ("base", "release", "mechanism"):
            (out / f"frame{dimension}d-{scenario}.json").write_text(
                json.dumps(document(dimension, scenario=scenario), indent=2) + "\n",
                encoding="utf-8",
            )
        expected[str(dimension)] = {
            f"case:{i}": tip(dimension, f"case:{i}") for i in range(1, 6 if dimension == 2 else 9)
        }
        expected[str(dimension)]["combination:1"] = tip(dimension, "combination:1")
    (out / "expected.json").write_text(json.dumps(expected, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    write_fixtures()
