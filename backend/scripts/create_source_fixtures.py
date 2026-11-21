"""Create synthetic inputs from the checked-in frontend types; no customer data."""

import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "examples" / "source"


def save(name, value):
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / name).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


definitions = {
    "patterns": [{"id": 1, "name": "Tip", "type": "Other", "selfWeight": 0}],
    "massSources": [
        {
            "id": 1,
            "name": "Mass",
            "elementSelfMass": True,
            "fromLoads": False,
            "gravity": 9.80665,
            "patterns": [],
        }
    ],
    "functions": [
        {
            "id": 1,
            "name": "Pulse",
            "type": "Time History",
            "damping": 0.05,
            "points": [[0, 0], [1, 1], [2, 0]],
        }
    ],
    "loadCases": [
        {
            "id": 1,
            "name": "Static",
            "type": "Linear Static",
            "patterns": [{"patternId": 1, "factor": 1}],
        }
    ],
    "combinations": [
        {"id": 1, "name": "Service", "method": "Linear Add", "cases": [{"caseId": 1, "factor": 1}]}
    ],
}
two = {
    "version": 1,
    "nodes": [
        {"id": 1, "x": 0, "y": 0, "restraints": {"ux": True, "uy": True, "rz": True}},
        {"id": 2, "x": 3, "y": 0, "restraints": {"ux": False, "uy": False, "rz": False}},
        {"id": 3, "x": 3, "y": 2, "restraints": {"ux": False, "uy": False, "rz": False}},
    ],
    "frames": [{"id": 1, "nodes": [1, 2], "E": 200e6, "A": 0.01, "I": 8.33e-6}],
    "areas": [],
    "definitions": {**copy.deepcopy(definitions), "areaSections": []},
    "loads": [{"id": 1, "target": "node:2", "patternId": 1, "values": [0, -1, 0.5]}],
}
save("fea2d-frame.json", two)
area = copy.deepcopy(two)
area["areas"] = [
    {
        "id": 1,
        "nodes": [1, 2, 3],
        "E": 30e6,
        "nu": 0.2,
        "thickness": 0.2,
        "behavior": "plane-stress",
    }
]
area["loads"].append({"id": 2, "target": "area:1", "patternId": 1, "values": [2, -3, 0]})
save("fea2d-area.json", area)
save("fea2d-geometry.json", {"version": 1, "nodes": two["nodes"], "frames": [], "areas": []})
three = {
    **copy.deepcopy(definitions),
    "version": 2,
    "nodes": [
        {"id": 1, "x": 0, "y": 0, "z": 0, "restraints": ["UX", "UY", "UZ", "RX", "RY", "RZ"]},
        {"id": 2, "x": 3, "y": 0, "z": 0, "restraints": []},
        {"id": 3, "x": 3, "y": 2, "z": 0, "restraints": []},
    ],
    "frames": [
        {
            "id": 1,
            "nodes": [1, 2],
            "sectionId": "sec-rectangle",
            "rotation": 90,
            "releasesI": [],
            "releasesJ": ["RZ"],
        }
    ],
    "shells": [],
    "shellSections": [],
    "constraints": [],
    "groups": [],
    "loads": [{"id": 1, "patternId": 1, "target": "node:2", "values": [0, 0, -1, 0, 0.5, 0]}],
}
library = {
    "materials": [
        {
            "id": "mat-steel",
            "name": "Synthetic steel",
            "type": "Steel",
            "youngsModulus": 200000,
            "poissonRatio": 0.3,
            "density": 7850,
            "source": "user",
            "createdAt": "2026-10-22T00:00:00Z",
        }
    ],
    "sections": [
        {
            "id": "sec-rectangle",
            "name": "Synthetic 200 x 300",
            "type": "Rectangular",
            "materialId": "mat-steel",
            "area": 60000,
            "Ix": 450000000,
            "Iy": 200000000,
            "dimensions": {"width": 200, "height": 300},
            "source": "user",
            "createdAt": "2026-10-22T00:00:00Z",
        }
    ],
}
save("fea3d-frame-missing-j.json", {"model": three, "library": library})
save("fea3d-missing-library.json", three)
circle_library = copy.deepcopy(library)
circle_library["sections"][0].update(
    {
        "type": "Circular",
        "dimensions": {"diameter": 100},
        "area": 7853.981633974483,
        "Ix": 4908738.521234052,
        "Iy": 4908738.521234052,
    }
)
save("fea3d-frame.json", {"model": three, "library": circle_library})
shell = copy.deepcopy(three)
shell["shells"] = [{"id": 1, "nodes": [1, 2, 3], "sectionId": "1"}]
shell["shellSections"] = [
    {
        "id": 1,
        "name": "Synthetic shell",
        "materialId": "mat-steel",
        "thickness": 0.2,
        "behavior": "Shell-Thin",
    }
]
shell["loads"].append({"id": 2, "target": "shell:1", "patternId": 1, "values": [0, 0, -2, 0, 0, 0]})
save("fea3d-shell.json", {"model": shell, "library": circle_library})
bad = copy.deepcopy(two)
bad["frames"][0]["nodes"][1] = 999
save("invalid-reference.json", bad)
save("fea3d-legacy.json", {"points": three["nodes"], "lines": [[1, 2]], "faces": [[1, 2, 3]]})
