"""Actual installed no-Pynite CLI and Windows isolated building static replay."""

import importlib.metadata
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import UUID, uuid4

import fea_backend
from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.domain.building_results import PIER_FIELDS, STORY_FIELDS
from fea_backend.domain.contracts import PlanInput, ResultField
from fea_backend.domain.execution import ProcessLimits, SolveContext
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.solvers.native.connected3d.adapter import ENGINE
from fea_backend.solvers.native.connected3d.building_benchmarks import benchmark
from fea_backend.solvers.native.connected3d.verification import POLICY
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner.numerical import execute

ROOT = Path(__file__).resolve().parents[1]
MODES = ("columns", "frame-wall", "rigid-gravity")


def main() -> None:
    assert not any(
        dist.metadata["Name"].casefold() == "pynitefea"
        for dist in importlib.metadata.distributions()
    )
    out = ROOT / "examples/native-building"
    out.mkdir(exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="building-replay-", dir=ROOT / ".tools"))
    registry = production_registry((ENGINE,))
    assert len(registry.available()) == 1, registry.excluded
    observations = []
    for mode in MODES:
        model = CanonicalModel.model_validate(benchmark(mode))
        fields = STORY_FIELDS + (PIER_FIELDS if model.building.piers else ())
        behaviors = {e.formulation for e in model.elements if e.kind == "surface"}
        if behaviors:
            fields += ("shell_surface_stress",)
            if behaviors != {"Plate-Thin"}:
                fields += ("shell_membrane_force",)
            if behaviors != {"Membrane"}:
                fields += ("shell_bending_moment", "shell_shear_force")
        request = PlanInput.model_validate(
            dict(
                analysis=dict(
                    kind="linear_static",
                    case_ids=["case:1"],
                    output_fields=fields,
                    wall_time_seconds=60,
                    memory_mib=512,
                ),
                solver=dict(mode="auto", allowed_engines=[ENGINE]),
                settings=dict(compiler=POLICY.model_dump(mode="json"), postprocessing={}),
            )
        )
        source = out / f"{mode}.json"
        request_path = out / f"{mode}.request.json"
        source.write_text(model.model_dump_json(indent=2) + "\n", encoding="utf-8")
        request_path.write_text(request.model_dump_json(indent=2) + "\n", encoding="utf-8")
        preview = Planner(registry).preview(
            model, UUID(int=2415), content_hash(model), request, ResourceLimits()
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
            directory / mode,
        )
        assert header.quality == "passed" and measurements.exit_code == 0, measurements
        rows = [
            ResultField.model_validate_json(line)
            for line in (directory / mode / "output/fields.jsonl").read_bytes().splitlines()
        ]
        assert rows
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
                str(UUID(int=2415)),
                "--normalize",
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        )
        bundle = json.loads(cli.stdout)
        assert bundle["quality"] == "passed"
        (out / f"{mode}.results.json").write_text(
            json.dumps(
                dict(
                    quality=bundle["quality"],
                    fields=[
                        r for r in bundle["fields"] if r["field"] in STORY_FIELDS + PIER_FIELDS
                    ],
                    source_hash=digest(source.read_bytes()),
                    request_hash=digest(request_path.read_bytes()),
                ),
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        observations.append(
            dict(
                mode=mode,
                quality=header.quality,
                cli_quality=bundle["quality"],
                source_hash=digest(source.read_bytes()),
                request_hash=digest(request_path.read_bytes()),
                raw_checksum=header.manifest.raw_checksum,
                fields_checksum=header.fields_checksum,
                process=measurements.model_dump(mode="json"),
            )
        )
        print(mode + ": CLI/isolated quality passed", flush=True)
    installed = Path(fea_backend.__file__).resolve().parent
    checkout = ROOT / "src/fea_backend"
    files = sorted(checkout.rglob("*.py"))
    equal = all(p.read_bytes() == (installed / p.relative_to(checkout)).read_bytes() for p in files)
    assert equal and installed != checkout
    report = dict(
        schema_version="native-building-installed-replay/1",
        engine=ENGINE,
        pynite_installed=False,
        non_editable_install=True,
        source_files=len(files),
        installed_source_matches=equal,
        base_runtime="reuse prior verified 30 locked dependencies; package replaced with new wheel",
        observations=observations,
        verification=registry.available()[0].verification.model_dump(mode="json"),
    )
    (out / "installed-replay.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
