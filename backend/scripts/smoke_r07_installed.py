"""Installed frontend source -> actual installed connected CLI; independent statics only."""

import json
import math
import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from uuid import UUID

import numpy as np

import fea_backend
from fea_backend.native_policy import imported_vendor_modules
from fea_backend.preprocessing.importers import import_document

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "examples/native-completion/R07"
assert not Path(fea_backend.__file__).resolve().is_relative_to(ROOT / "src")
inputs = OUT / "installed-inputs"
inputs.mkdir(exist_ok=True)
observations = []
for kind in ("floor", "body", "rigid-uniform", "building"):
    source = json.loads((OUT / f"{kind}.json").read_bytes())
    imported = import_document(json.dumps(source).encode(), "frontend-fea3d-workspace-v1")
    model = imported.canonical_model
    assert model is not None, imported.issues
    canonical = inputs / f"{kind}-canonical.json"
    canonical.write_text(model.model_dump_json(indent=2) + "\n", encoding="utf-8")
    request = json.loads((ROOT / "examples/plans/static-normalized-request.json").read_bytes())
    request["analysis"]["output_fields"] = [
        "nodal_translation",
        "nodal_rotation",
        "support_force",
        "support_moment",
        "member_force",
        "member_displacement",
        "constraint_force",
        "constraint_moment",
    ]
    compiler = request["settings"]["compiler"]
    compiler.update(constraint_policy="spatial_rigid_3d", shell_policy="planar_surface_cartesian")
    if kind == "building":
        request["analysis"]["output_fields"] += [
            "story_translation",
            "story_rotation",
            "story_drift",
            "story_drift_ratio",
            "story_max_drift_ratio",
            "story_force",
            "story_moment",
            "pier_force",
            "pier_moment",
        ]
        # Intentionally keep physical source order and append UZ last, rather than sorting.
        # The real CLI must compile with the normalized settings from its frozen plan.
        compiler["prescribed_displacements"] = [
            dict(node_id=s.node_id, dof="UX", value=0.002)
            for s in model.supports
            if "UX" in s.fixed_dofs
        ]
        compiler["prescribed_displacements"].append(dict(node_id="node:1", dof="UZ", value=-1e-5))
    request_file = inputs / f"{kind}-request.json"
    request_file.write_text(json.dumps(request, indent=2) + "\n", encoding="utf-8")
    process = subprocess.run(
        [
            sys.executable,
            "-I",
            "-m",
            "fea_backend.cli",
            "solve-model",
            str(canonical),
            "--engine",
            "native-connected-3d",
            "--request",
            str(request_file),
            "--revision-id",
            str(UUID(int=77)),
            "--normalize",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    assert process.returncode == 0, process.stdout + process.stderr
    bundle = json.loads(process.stdout)
    assert bundle["quality"] == "passed" and bundle["manifest"]["engine"] == "native-connected-3d"
    rows = bundle["fields"]
    checks = []

    def check(field, entity, expected, components=None, *, rows=rows, kind=kind, checks=checks):
        row = next(r for r in rows if r["field"] == field and r["entity_id"] == entity)
        actual = (
            row["components"]
            if components is None
            else [row["components"][row["component_names"].index(c)] for c in components]
        )
        assert all(
            math.isclose(a, e, rel_tol=2e-9, abs_tol=1e-7)
            for a, e in zip(actual, expected, strict=True)
        ), (kind, field, actual, expected)
        checks.append(
            dict(
                field=field,
                entity=entity,
                expected=expected,
                actual=actual,
                absolute_errors=[abs(a - e) for a, e in zip(actual, expected, strict=True)],
            )
        )

    if kind == "floor":
        # Independent condensed cantilever energy; slave rotations stay free.
        ref = source["model"]["constraints"][0]["referenceNodeId"]
        nodes = {n["id"]: n for n in source["model"]["nodes"]}
        k = np.zeros((3, 3))
        for n in source["model"]["constraints"][0]["nodes"]:
            dx, dy = nodes[n]["x"] - nodes[ref]["x"], nodes[n]["y"] - nodes[ref]["y"]
            a = np.array([[1, 0, -dy], [0, 1, dx]])
            k += a.T @ np.diag([3 * 200e9 * 4e-6 / 27, 3 * 200e9 * 8e-6 / 27]) @ a
        k[2, 2] += (200e9 / 2.6) * 1e-5 / 3
        ux, uy, rz = np.linalg.solve(k, np.array([1000.0, 500.0, 1000.0]))
        check("nodal_translation", f"node:{ref}", [ux, uy], ["UX", "UY"])
        check("nodal_rotation", f"node:{ref}", [rz], ["RZ"])
    elif kind == "body":
        check("constraint_force", "node:3", [-2000.0], ["FZ"])
        check("constraint_force", "node:4", [1000.0], ["FZ"])
        assert any(
            r["station_reference"] == "elastic_face"
            for r in rows
            if r["field"] == "member_displacement"
        )
        assert any(
            r.get("generated_for_member") and r.get("rigid_reference_node_id")
            for r in rows
            if r["field"] == "constraint_force"
        )
    elif kind == "rigid-uniform":
        q = np.array([0.0, -1000.0, -7850 * 0.01 * 9.80665])
        check("support_force", "node:1", (-3 * q).tolist())
        check("support_moment", "node:1", (-np.cross([1.5, 0, 0], 3 * q)).tolist())
    else:
        nodes = {
            f"node:{n['id']}": np.array([n["x"], n["y"], n["z"]]) for n in source["model"]["nodes"]
        }
        for level in (1, 2, 3):
            force, moment = np.zeros(3), np.zeros(3)
            for load in source["model"]["loads"]:
                p = nodes[load["target"]]
                if p[2] > (level - 1) * 3:
                    f = np.array(load["values"][:3]) * 1000
                    force += f
                    moment += np.array(load["values"][3:]) * 1000 + np.cross(
                        p - [0, 0, (level - 1) * 3], f
                    )
            check("story_force", f"story{level}", force.tolist())
            check("story_moment", f"story{level}", moment.tolist())
        for s in model.supports:
            if "UX" in s.fixed_dofs:
                check("nodal_translation", s.node_id, [0.002], ["UX"])
        check("nodal_translation", "node:1", [-1e-5], ["UZ"])
        assert {
            r["building_location"]["interface"] for r in rows if r["field"] == "pier_force"
        } == {"top", "bottom"}
    observations.append(
        dict(
            kind=kind,
            quality=bundle["quality"],
            checks=checks,
            exit_code=process.returncode,
            input_prescribed_displacements=compiler["prescribed_displacements"],
        )
    )
vendors = imported_vendor_modules()
assert not vendors
report = dict(
    installed_package=str(Path(fea_backend.__file__).resolve()),
    installed_source_sha256={
        "src/fea_backend/" + p.relative_to(ROOT / "src/fea_backend").as_posix(): sha256(
            (
                Path(fea_backend.__file__).resolve().parent
                / p.relative_to(ROOT / "src/fea_backend")
            ).read_bytes()
        ).hexdigest()
        for p in (ROOT / "src/fea_backend").rglob("*.py")
    },
    cli=observations,
    vendor_modules_imported=vendors,
)
(OUT / "installed-connected.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
print(json.dumps(report))
