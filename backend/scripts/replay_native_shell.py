"""Replay synthetic MITC4/EB CLI and actual isolated Worker using this Python install."""

import importlib.metadata
import json
import math
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path
from uuid import UUID, uuid4

import fea_backend
from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.domain.contracts import PlanInput, ResultField
from fea_backend.domain.execution import ProcessLimits, SolveContext
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.solvers.native.shell.adapter import ENGINE
from fea_backend.solvers.native.shell.verification import POLICY, benchmark_model
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner.numerical import execute

ROOT = Path(__file__).resolve().parents[1]
ALL = (
    "nodal_translation",
    "nodal_rotation",
    "support_force",
    "support_moment",
    "member_force",
    "member_displacement",
    "shell_membrane_force",
    "shell_bending_moment",
    "shell_shear_force",
    "shell_surface_stress",
)


def main() -> None:
    out = ROOT / "examples/native-shell"
    out.mkdir(exist_ok=True)
    work = ROOT / ".tools"
    work.mkdir(exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="mitc4-replay-", dir=work))
    registry = production_registry((ENGINE,))
    assert len(registry.available()) == 1, registry.excluded
    observations = []
    for mode in ("pure", "mixed", "pressure", "selfweight", "settlement"):
        value = benchmark_model(mixed=mode == "mixed")
        compiler = POLICY.model_dump(mode="json")
        if mode == "pressure":
            value["loads"] = [
                dict(
                    id="pressure",
                    kind="normal_pressure",
                    pattern_id="pattern",
                    target_id="shell",
                    pressure=2.0,
                )
            ]
        if mode == "selfweight":
            value["loads"] = []
            value["gravity"] = [0, 0, -10]
            value["load_patterns"][0]["self_weight_multiplier"] = 1
        if mode == "settlement":
            compiler["prescribed_displacements"] = [
                dict(node_id=n, dof="UZ", value=0.002) for n in ("n0", "n3")
            ]
        model = CanonicalModel.model_validate(value)
        request = PlanInput.model_validate(
            dict(
                analysis=dict(
                    kind="linear_static",
                    case_ids=["case"],
                    output_fields=list(ALL),
                    wall_time_seconds=60,
                    memory_mib=512,
                ),
                solver=dict(mode="auto", allowed_engines=[ENGINE]),
                settings=dict(compiler=compiler, postprocessing={}),
            )
        )
        source = out / f"{mode}.json"
        request_path = out / f"{mode}.request.json"
        source.write_text(model.model_dump_json(indent=2) + "\n", encoding="utf-8")
        request_path.write_text(request.model_dump_json(indent=2) + "\n", encoding="utf-8")
        preview = Planner(registry).preview(
            model, UUID(int=23), content_hash(model), request, ResourceLimits()
        )
        assert preview.plan is not None, preview
        context = SolveContext(
            model=model,
            plan=preview.plan,
            attempt_id=uuid4(),
            result_id=uuid4(),
            limits=ProcessLimits(wall_seconds=60, cpu_seconds=60, memory_mib=512),
        )
        header, measurements = execute(context, directory / mode)
        assert header.quality == "passed" and measurements.exit_code == 0, measurements
        fields = [
            ResultField.model_validate_json(line)
            for line in (directory / mode / "output/fields.jsonl").read_bytes().splitlines()
        ]
        if mode in {"pure", "mixed", "settlement"}:
            EI = 1e7 * 0.1**3 / 12 + (200 if mode == "mixed" else 0)
            expected = -1 / (2 * EI) + (0.002 if mode == "settlement" else 0)
            observed = next(
                r for r in fields if r.field == "nodal_translation" and r.entity_id == "n1"
            ).components[2]
            quantity = "n1 UZ (m)"
        else:
            expected = 2.0 if mode == "pressure" else 100.0
            observed = sum(r.components[2] or 0.0 for r in fields if r.field == "support_force")
            quantity = "total support FZ (N)"
        assert observed is not None and math.isclose(
            observed,
            expected,
            rel_tol=2e-10,
            abs_tol=1e-7 if mode in {"pressure", "selfweight"} else 1e-12,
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
                str(UUID(int=23)),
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
        assert len(stress) == 8 and {r.surface_side for r in stress} == {"top", "bottom"}
        observations.append(
            dict(
                mode=mode,
                quality=header.quality,
                cli_quality=bundle["quality"],
                quantity=quantity,
                observed=observed,
                expected=expected,
                absolute_error=abs(observed - expected),
                surface_stress_rows=len(stress),
                source_hash=digest(source.read_bytes()),
                request_hash=digest(request_path.read_bytes()),
                raw_checksum=header.manifest.raw_checksum,
                fields_checksum=header.fields_checksum,
                process=measurements.model_dump(mode="json"),
            )
        )
        print(mode + ": CLI/isolated quality passed", flush=True)
    installed = Path(fea_backend.__file__).resolve().parent
    source_root = ROOT / "src/fea_backend"
    files = sorted(source_root.rglob("*.py"))
    equal = all(
        p.read_bytes() == (installed / p.relative_to(source_root)).read_bytes() for p in files
    )
    assert equal, "Installed source differs from checkout"
    report = dict(
        schema_version="native-shell-installed-replay/1",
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
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {k: v for k, v in report.items() if k not in {"observations", "verification"}}, indent=2
        )
    )


if __name__ == "__main__":
    main()
