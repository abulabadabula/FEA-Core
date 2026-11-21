"""Installed CLI/isolated replay for CST membrane and general planar Q4/MITC4."""

import importlib.metadata
import json
import math
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path
from uuid import UUID, uuid4

import numpy as np

import fea_backend
from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.domain.contracts import PlanInput, ResultField
from fea_backend.domain.execution import ProcessLimits, SolveContext
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.solvers.native.shell.adapter import ENGINE
from fea_backend.solvers.native.shell.verification import (
    PLANAR_POLICY,
    planar_benchmark,
    surface_outputs,
)
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner.numerical import execute

ROOT = Path(__file__).resolve().parents[1]
CASES = (
    ("triangle-membrane", "pure"),
    ("triangle-membrane", "mixed"),
    ("triangle-membrane", "selfweight"),
    ("quad-membrane", "pure"),
    ("quad-shell", "pure"),
    ("quad-shell", "mixed"),
    ("quad-shell", "pressure"),
    ("quad-shell", "selfweight"),
)


def main() -> None:
    out = ROOT / "examples/native-planar"
    out.mkdir(exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="planar-replay-", dir=ROOT / ".tools"))
    registry = production_registry((ENGINE,))
    assert len(registry.available()) == 1, registry.excluded
    observations = []
    for kind, mode in CASES:
        name = kind + "-" + mode
        value = planar_benchmark(kind, mixed=mode == "mixed")
        if mode == "pressure":
            value["loads"] = [
                dict(
                    id="p",
                    kind="normal_pressure",
                    pattern_id="pattern",
                    target_id="shell",
                    pressure=1.0,
                )
            ]
        if mode == "selfweight":
            value["loads"] = []
            value["gravity"] = [0, 0, -10] if kind == "quad-shell" else [10, 0, 0]
            value["load_patterns"][0]["self_weight_multiplier"] = 1
        model = CanonicalModel.model_validate(value)
        request = PlanInput.model_validate(
            dict(
                analysis=dict(
                    kind="linear_static",
                    case_ids=["case"],
                    output_fields=surface_outputs(
                        "Shell-Thick" if kind == "quad-shell" else "Membrane"
                    ),
                    wall_time_seconds=60,
                    memory_mib=512,
                ),
                solver=dict(mode="auto", allowed_engines=[ENGINE]),
                settings=dict(compiler=PLANAR_POLICY.model_dump(mode="json"), postprocessing={}),
            )
        )
        source, request_path = out / f"{name}.json", out / f"{name}.request.json"
        source.write_text(model.model_dump_json(indent=2) + "\n", encoding="utf-8")
        request_path.write_text(request.model_dump_json(indent=2) + "\n", encoding="utf-8")
        preview = Planner(registry).preview(
            model, UUID(int=2303), content_hash(model), request, ResourceLimits()
        )
        assert preview.plan is not None, preview
        header, measurements = execute(
            SolveContext(
                model=model,
                plan=preview.plan,
                attempt_id=uuid4(),
                result_id=uuid4(),
                limits=ProcessLimits(wall_seconds=60, cpu_seconds=60, memory_mib=512),
            ),
            directory / name,
        )
        assert header.quality == "passed" and measurements.exit_code == 0, measurements
        fields = [
            ResultField.model_validate_json(line)
            for line in (directory / name / "output/fields.jsonl").read_bytes().splitlines()
        ]
        proof = {}
        if mode in {"pure", "mixed"}:
            expected = (
                -0.0005 if kind == "quad-shell" else 1 / (1e6 + (2e5 if mode == "mixed" else 0))
            )
            row = next(r for r in fields if r.field == "nodal_translation" and r.entity_id == "n1")
            observed = row.components[2 if kind == "quad-shell" else 0]
            quantity = "n1 " + ("UZ" if kind == "quad-shell" else "UX") + " (m)"
            assert observed is not None and math.isclose(
                observed, expected, rel_tol=2e-10, abs_tol=1e-12
            )
        else:
            supports = [r for r in fields if r.field == "support_force"]
            force = sum(
                (np.array([v or 0 for v in row.components]) for row in supports), np.zeros(3)
            )
            moment = sum(
                (
                    np.array([v or 0 for v in row.components])
                    for row in fields
                    if row.field == "support_moment"
                ),
                np.zeros(3),
            )
            moment += sum(
                (np.cross(row.coordinates, [v or 0 for v in row.components]) for row in supports),
                np.zeros(3),
            )
            if kind == "triangle-membrane":
                expected_force, expected_moment = [-100, 0, 0], [0, 0, 50]
                observed, expected, quantity = float(force[0]), -100.0, "support FX (N)"
            else:
                q = 1 if mode == "pressure" else 100
                expected_force, expected_moment = [0, 0, 1.15 * q], [0.665 * q, -0.6 * q, 0]
                observed, expected, quantity = float(force[2]), 1.15 * q, "support FZ (N)"
            np.testing.assert_allclose(force, expected_force, atol=1e-7)
            np.testing.assert_allclose(moment, expected_moment, atol=1e-7)
            proof = dict(
                observed_force=force.tolist(),
                expected_force=expected_force,
                observed_moment=moment.tolist(),
                expected_moment=expected_moment,
            )
        cli = subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "fea_backend.cli",
                "solve-model",
                str(source),
                "--engine",
                ENGINE,
                "--request",
                str(request_path),
                "--revision-id",
                str(UUID(int=2303)),
                "--normalize",
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        )
        bundle = json.loads(cli.stdout)
        assert bundle["quality"] == "passed" and bundle["manifest"]["engine"] == ENGINE
        stress = [r for r in fields if r.field == "shell_surface_stress"]
        assert len(stress) == (4 if kind == "triangle-membrane" else 8)
        assert {r.topology for r in stress} == (
            {"shell3"} if kind == "triangle-membrane" else {"shell4"}
        )
        observations.append(
            dict(
                kind=kind,
                mode=mode,
                quality=header.quality,
                cli_quality=bundle["quality"],
                quantity=quantity,
                observed=observed,
                expected=expected,
                absolute_error=abs(observed - expected),
                surface_stress_rows=len(stress),
                resultant_proof=proof,
                source_hash=digest(source.read_bytes()),
                request_hash=digest(request_path.read_bytes()),
                raw_checksum=header.manifest.raw_checksum,
                fields_checksum=header.fields_checksum,
                process=measurements.model_dump(mode="json"),
            )
        )
        print(name + ": CLI/isolated quality passed", flush=True)
    installed = Path(fea_backend.__file__).resolve().parent
    source_root = ROOT / "src/fea_backend"
    files = sorted(source_root.rglob("*.py"))
    equal = all(
        p.read_bytes() == (installed / p.relative_to(source_root)).read_bytes() for p in files
    )
    assert equal, "Installed source differs from checkout"
    report = dict(
        schema_version="native-planar-installed-replay/1",
        engine=ENGINE,
        python=sys.version.split()[0],
        distribution_version=version("fea-backend"),
        numpy_version=version("numpy"),
        scipy_version=version("scipy"),
        pynite_installed=any(
            dist.metadata["Name"].casefold() == "pynitefea"
            for dist in importlib.metadata.distributions()
        ),
        non_editable_install=installed != source_root,
        source_files=len(files),
        installed_source_matches=equal,
        observations=observations,
        verification=registry.available()[0].verification.model_dump(mode="json"),
    )
    (out / "installed-replay.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps({k: v for k, v in report.items() if k not in {"observations", "verification"}})
    )


if __name__ == "__main__":
    main()
