"""Replay installed native spatial CLI and isolated Worker without a database/vendor.

Run with the Python interpreter of the installation being verified, preferably -I.
Only synthetic project inputs and this script's new workspace directory are used.
"""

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
from fea_backend.solvers.native.frame3d.adapter import Native3DAdapter
from fea_backend.solvers.native.frame3d.verification import verification_report, verify
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner.numerical import execute

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    canonical = ROOT / "examples/canonical/frame3d-cantilever.json"
    request_path = ROOT / "examples/native3d/request.json"
    request = PlanInput.model_validate_json(request_path.read_bytes())
    model = CanonicalModel.model_validate_json(canonical.read_bytes())
    available = production_registry(("native-3d",))
    assert len(available.available()) == 1, available.excluded
    preview = Planner(available).preview(
        model, UUID(int=24), content_hash(model), request, ResourceLimits()
    )
    assert preview.plan is not None, preview
    context = SolveContext(
        model=model,
        plan=preview.plan,
        attempt_id=uuid4(),
        result_id=uuid4(),
        limits=ProcessLimits(wall_seconds=60, cpu_seconds=60, memory_mib=512),
    )
    base = ROOT / ".tools"
    base.mkdir(exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="native3d-replay-", dir=base))
    header, measurements = execute(context, directory / "attempt")
    assert header.quality == "passed" and measurements.exit_code == 0, measurements
    rows = [
        ResultField.model_validate_json(line)
        for line in (directory / "attempt/output/fields.jsonl").read_bytes().splitlines()
    ]
    tip = next(r for r in rows if r.field == "nodal_translation" and r.entity_id == "node:j")
    assert tip.components[1] is not None and math.isclose(
        tip.components[1], -0.005625, rel_tol=2e-11, abs_tol=1e-13
    )
    cli = subprocess.run(
        [
            sys.executable,
            "-I",
            "-m",
            "fea_backend.cli",
            "solve-model",
            str(canonical),
            "--engine",
            "native-3d",
            "--request",
            str(request_path),
            "--revision-id",
            str(UUID(int=24)),
            "--normalize",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    bundle = json.loads(cli.stdout)
    assert bundle["quality"] == "passed" and bundle["manifest"]["engine"] == "native-3d"
    installed = Path(fea_backend.__file__).resolve().parent
    source = ROOT / "src/fea_backend"
    paths = sorted(source.rglob("*.py"))
    equal = all(p.read_bytes() == (installed / p.relative_to(source)).read_bytes() for p in paths)
    assert equal, "Installed implementation differs from checkout"
    report = dict(
        suite_version="native3d-installed-replay/1",
        python=sys.version.split()[0],
        distribution_version=version("fea-backend"),
        numpy_version=version("numpy"),
        scipy_version=version("scipy"),
        pynite_installed=any(
            dist.metadata["Name"].casefold() == "pynitefea"
            for dist in importlib.metadata.distributions()
        ),
        non_editable_install=installed != source,
        installed_source_files=len(paths),
        installed_source_matches=equal,
        cli_quality=bundle["quality"],
        isolated_worker_quality=header.quality,
        measurements=measurements.model_dump(mode="json"),
        tip_uy=tip.components[1],
        expected_tip_uy=-0.005625,
        raw_checksum=header.manifest.raw_checksum,
        fields_checksum=header.fields_checksum,
        canonical_hash=content_hash(model),
        request_hash=digest(request_path.read_bytes()),
        analytic=verification_report(Native3DAdapter()),
        receipt=verify(Native3DAdapter()).model_dump(mode="json"),
    )
    output = ROOT / "examples/native3d/installed-replay.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps({k: v for k, v in report.items() if k not in {"analytic", "receipt"}}, indent=2)
    )


if __name__ == "__main__":
    main()
