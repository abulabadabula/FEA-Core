"""Synthetic surface source documents and independent continuum/strip expectations, SI.

No solver, compiler, verification helper or FE operator imports. These are software
verification inputs, not engineering defaults or user project data.
"""

import json
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
KINDS = (
    "plane-stress",
    "plane-strain",
    "membrane",
    "plate-thin",
    "shell-thin",
    "shell-thick",
    "mixed",
)
E, T, RHO = 1e7, 0.1, 100.0
D = E * T**3 / 12  # nu=0 for the cylindrical strip specimens.


def dimension(kind):
    return 2 if kind.startswith("plane-") else 3


def source_profile(kind):
    return "frontend-fea2d-v1" if dimension(kind) == 2 else "frontend-fea3d-workspace-v1"


def document(kind, *, triangle=False, pressure=False, reversed_normal=False):
    definitions = dict(
        patterns=[dict(id=1, name="R06 synthetic applied", type="Other", selfWeight=0)],
        massSources=[],
        functions=[],
        loadCases=[
            dict(
                id=1,
                name="R06 static",
                type="Linear Static",
                patterns=[dict(patternId=1, factor=1)],
            )
        ],
        combinations=[],
    )
    coordinates = [(0, 0), (1, 0), (1, 1), (0, 1)]
    if dimension(kind) == 2:
        return dict(
            version=1,
            nodes=[
                dict(id=i + 1, x=x, y=y, restraints=dict(ux=i in (0, 3), uy=i == 0, rz=False))
                for i, (x, y) in enumerate(coordinates)
            ],
            frames=[],
            areas=[
                dict(
                    id=i + 1,
                    nodes=ids,
                    E=E / 1000,
                    nu=0.25,
                    thickness=T,
                    behavior=kind,
                    massDensity=RHO,
                )
                for i, ids in enumerate(([1, 2, 3], [1, 3, 4]) if triangle else ([1, 2, 3, 4],))
            ],
            definitions={**definitions, "areaSections": []},
            loads=[
                dict(id=i, patternId=1, target=f"node:{i}", values=[0.0005, 0, 0]) for i in (2, 3)
            ],
        )
    value = json.loads((BACKEND / "examples/clients/cantilever-fea3d.json").read_bytes())
    material = value["library"]["materials"][0]
    material.update(youngsModulus=E / 1e6, poissonRatio=0, density=RHO)
    section = value["library"]["sections"][0]
    section.update(
        type="Custom",
        materialId=material["id"],
        area=10000,
        Ix=1e7,
        Iy=2e7,
        dimensions=dict(area=10000, Ix=1e7, Iy=2e7),
        torsion=dict(
            J=1e7, unit="mm4", method="explicit", source="R06 synthetic independent strip section"
        ),
    )
    behavior = {
        "membrane": "Membrane",
        "plate-thin": "Plate-Thin",
        "shell-thin": "Shell-Thin",
        "shell-thick": "Shell-Thick",
        "mixed": "Shell-Thin",
    }[kind]
    nodes = [
        dict(
            id=i + 1,
            x=x,
            y=y,
            z=0,
            restraints=["UX", "UY", "UZ", "RX", "RY", "RZ"] if i in (0, 3) else [],
        )
        for i, (x, y) in enumerate(coordinates)
    ]
    loads = [
        dict(id=i, patternId=1, target=f"node:{i}", values=[0, 0, 0, 0, 0.0005, 0]) for i in (2, 3)
    ]
    if kind == "membrane":
        loads = [
            dict(
                id=1,
                patternId=1,
                target="shell:1",
                values=[0.001, 0, 0, 0, 0, 0],
                kind="surface_traction",
                coordinateSystem="local",
            )
        ]
    if pressure:
        loads = [
            dict(
                id=1,
                patternId=1,
                target="shell:1",
                values=[0.001, 0, 0, 0, 0, 0],
                kind="normal_pressure",
                coordinateSystem="local",
            )
        ]
    connectivity = [1, 4, 3, 2] if reversed_normal else [1, 2, 3, 4]
    shells = [
        dict(id=i + 1, nodes=ids, sectionId="1")
        for i, ids in enumerate(([1, 2, 3], [1, 3, 4]) if triangle else (connectivity,))
    ]
    value["model"] = dict(
        version=2,
        **definitions,
        nodes=nodes,
        frames=[
            dict(
                id=i + 1,
                nodes=ends,
                sectionId=section["id"],
                rotation=0,
                releasesI=[],
                releasesJ=[],
            )
            for i, ends in enumerate(([1, 2], [4, 3]) if kind == "mixed" else ())
        ],
        shells=shells,
        shellSections=[
            dict(
                id=1,
                name="R06 synthetic surface",
                materialId=material["id"],
                thickness=T,
                behavior=behavior,
            )
        ],
        constraints=[],
        groups=[],
        loads=loads,
    )
    return value


def expected_tip(kind):
    if dimension(kind) == 2:
        # Uniform sigma_x=F/(t*b), sigma_y=0, and plane-strain sigma_z=nu*sigma_x.
        return ("UX", (1 - 0.25**2 if kind == "plane-strain" else 1) / (E * T))
    if kind == "membrane":
        # Q4 end displacement under consistent uniform surface traction: q L²/(2Et).
        return ("UX", 1 / (2 * E * T))
    # Constant total end couple=1 Nm, strip curvature=M/(D+sum EI), no shear.
    return ("UZ", -1 / (2 * (D + (2 * E * 1e-5 if kind == "mixed" else 0))))


def browser_tip(kind):
    if kind in ("plate-thin", "shell-thin", "shell-thick"):
        shear = 1 / (2 * (5 / 6) * (E / 2) * T) if kind == "shell-thick" else 0
        return "UZ", -1 / (8 * D) - shear
    return expected_tip(kind)


def browser_document(kind):
    value = document(kind, pressure=kind in ("plate-thin", "shell-thin", "shell-thick"))
    if kind == "mixed":
        value["model"]["loads"].append(
            dict(
                id=4,
                patternId=1,
                target="shell:1",
                values=[0, 0, 0, 0, 0, 0],
                kind="normal_pressure",
                coordinateSystem="local",
            )
        )
    return value


def write_fixtures():
    out = BACKEND / "examples/native-completion/R06"
    out.mkdir(exist_ok=True)
    for kind in KINDS:
        (out / f"{kind}.json").write_text(
            json.dumps(document(kind), indent=2) + "\n", encoding="utf-8"
        )
        (out / f"browser-source-{kind}.json").write_text(
            json.dumps(browser_document(kind), indent=2) + "\n", encoding="utf-8"
        )
    (out / "expected.json").write_text(
        json.dumps(
            {
                kind: dict(zip(("component", "value"), expected_tip(kind), strict=True))
                for kind in KINDS
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    write_fixtures()
