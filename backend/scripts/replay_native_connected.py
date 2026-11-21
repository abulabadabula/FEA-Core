"""Non-editable, no-Pynite CLI and actual Windows isolated spatial connection replay."""

import importlib.metadata
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import UUID, uuid4

import fea_backend
from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.domain.contracts import PlanInput, ResultField
from fea_backend.domain.execution import ProcessLimits, SolveContext
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.solvers.native.connected3d.adapter import ENGINE
from fea_backend.solvers.native.connected3d.verification import (
    OUTPUTS,
    POLICY,
    floor_benchmark,
    rigid_benchmark,
    wall_benchmark,
)
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner.numerical import execute

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    assert not any(
        dist.metadata["Name"].casefold() == "pynitefea"
        for dist in importlib.metadata.distributions()
    )
    out = ROOT / "examples/native-connected"
    out.mkdir(exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="connected-replay-", dir=ROOT / ".tools"))
    registry = production_registry((ENGINE,))
    assert len(registry.available()) == 1, registry.excluded
    observations = []
    for name in ("floor", "wall", "rigid", "uniform", "eccentric", "selfweight"):
        value = (
            floor_benchmark()
            if name == "floor"
            else wall_benchmark()
            if name == "wall"
            else rigid_benchmark(distributed=name == "uniform")
        )
        if name == "eccentric":
            value["elements"][0]["end_geometry"].update(offset_i=[0, 0, 0.2], offset_j=[0, 0, 0.2])
        if name == "selfweight":
            value["loads"] = []
            value["gravity"] = [0, -10, 0]
            value["load_patterns"][0]["self_weight_multiplier"] = 1
        model = CanonicalModel.model_validate(value)
        fields = OUTPUTS + (
            (
                "shell_membrane_force",
                "shell_bending_moment",
                "shell_shear_force",
                "shell_surface_stress",
            )
            if name == "wall"
            else ()
        )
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
        source, request_path = out / f"{name}.json", out / f"{name}.request.json"
        source.write_text(model.model_dump_json(indent=2) + "\n", encoding="utf-8")
        request_path.write_text(request.model_dump_json(indent=2) + "\n", encoding="utf-8")
        preview = Planner(registry).preview(
            model, UUID(int=2410), content_hash(model), request, ResourceLimits()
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
        rows = [
            ResultField.model_validate_json(line)
            for line in (directory / name / "output/fields.jsonl").read_bytes().splitlines()
        ]
        assert any(r.field == "constraint_force" for r in rows)
        if name != "floor":
            assert all(
                r.station_reference == "elastic_face"
                for r in rows
                if r.location == "member_station"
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
                str(UUID(int=2410)),
                "--normalize",
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        )
        bundle = json.loads(cli.stdout)
        assert bundle["quality"] == "passed" and bundle["manifest"]["engine"] == ENGINE
        observations.append(
            dict(
                name=name,
                quality=header.quality,
                cli_quality=bundle["quality"],
                source_hash=digest(source.read_bytes()),
                request_hash=digest(request_path.read_bytes()),
                raw_checksum=header.manifest.raw_checksum,
                fields_checksum=header.fields_checksum,
                process=measurements.model_dump(mode="json"),
            )
        )
        print(name + ": CLI/isolated quality passed", flush=True)
    installed = Path(fea_backend.__file__).resolve().parent
    checkout = ROOT / "src/fea_backend"
    files = sorted(checkout.rglob("*.py"))
    equal = all(p.read_bytes() == (installed / p.relative_to(checkout)).read_bytes() for p in files)
    assert equal and installed != checkout
    report = dict(
        schema_version="native-connected-installed-replay/1",
        engine=ENGINE,
        python=sys.version.split()[0],
        pynite_installed=False,
        non_editable_install=True,
        source_files=len(files),
        installed_source_matches=equal,
        observations=observations,
        verification=registry.available()[0].verification.model_dump(mode="json"),
    )
    (out / "installed-replay.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
