"""Installed source importer -> actual installed plane/shell CLI, no checkout imports."""

import json
import math
import os
import subprocess
import sys
from pathlib import Path
from uuid import UUID

import fea_backend
from fea_backend.native_policy import imported_vendor_modules
from fea_backend.preprocessing.importers import import_document

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "examples/native-completion/R06"
assert not Path(fea_backend.__file__).resolve().is_relative_to(ROOT / "src")
inputs = OUT / "installed-inputs"
inputs.mkdir(exist_ok=True)
observations = []
for kind, component, expected in (
    ("plane-stress", "UX", 1 / (1e7 * 0.1)),
    # Independent unit strip pressure energy; no solver/reference imports.
    ("shell-thick", "UZ", -1 / (8 * (1e7 * 0.1**3 / 12)) - 1 / (2 * (5 / 6) * (1e7 / 2) * 0.1)),
    ("mixed", "UZ", -1 / (2 * (1e7 * 0.1**3 / 12 + 2 * 1e7 * 1e-5))),
):
    plane = kind == "plane-stress"
    source = OUT / (f"{kind}.json" if plane else f"browser-source-{kind}.json")
    result = import_document(
        source.read_bytes(), "frontend-fea2d-v1" if plane else "frontend-fea3d-workspace-v1"
    )
    model = result.canonical_model
    assert model is not None, result.issues
    canonical = inputs / f"{kind}-canonical.json"
    canonical.write_text(model.model_dump_json(indent=2) + "\n", encoding="utf-8")
    engine = "native-plane-2d" if plane else "native-shell-3d"
    request = json.loads((ROOT / "examples/plans/static-normalized-request.json").read_bytes())
    fields = (
        ["nodal_translation", "support_force", "plane_stress", "plane_strain"]
        if plane
        else [
            "nodal_translation",
            "nodal_rotation",
            "support_force",
            "support_moment",
            "shell_surface_stress",
            "shell_membrane_force",
            "shell_bending_moment",
            "shell_shear_force",
        ]
    )
    if kind == "mixed":
        fields += ["member_force", "member_displacement"]
    request["analysis"]["output_fields"] = fields
    request["settings"]["compiler"]["shell_policy"] = (
        "reject" if plane else "planar_surface_cartesian"
    )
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
            engine,
            "--request",
            str(request_file),
            "--revision-id",
            str(UUID(int=66)),
            "--normalize",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    assert process.returncode == 0, process.stdout + process.stderr
    bundle = json.loads(process.stdout)
    assert bundle["quality"] == "passed" and bundle["manifest"]["engine"] == engine
    row = next(
        r
        for r in bundle["fields"]
        if r["field"] == "nodal_translation" and r["entity_id"] == "node:2"
    )
    actual = row["components"][row["component_names"].index(component)]
    assert math.isclose(actual, expected, rel_tol=2e-11, abs_tol=1e-14)
    assert row["availability"] == ([True, True, False] if plane else [True, True, True])
    samples = [
        r
        for r in bundle["fields"]
        if r["field"] == ("plane_stress" if plane else "shell_surface_stress")
    ]
    assert len(samples) == (4 if plane else 8 if kind == "shell-thick" else 18)
    if not plane:
        assert {r["surface_side"] for r in samples} == {"top", "bottom"}
    observations.append(
        dict(
            kind=kind,
            engine=engine,
            component=component,
            expected=expected,
            actual=actual,
            absolute_error=abs(actual - expected),
            quality=bundle["quality"],
            samples=len(samples),
        )
    )
vendors = imported_vendor_modules()
assert not vendors
report = dict(
    installed_package=str(Path(fea_backend.__file__).resolve()),
    cli=observations,
    vendor_modules_imported=vendors,
)
(OUT / "installed-surfaces.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
print(json.dumps(report))
