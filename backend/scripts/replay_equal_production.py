"""Replay captured real Equal Worker contexts using the installed isolated runner and CLI."""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import fea_backend
from fea_backend.domain.contracts import PlanInput, ResultBundle
from fea_backend.domain.execution import SolveContext
from fea_backend.domain.planning import SolverSelection
from fea_backend.solvers.native.equal_adapter import NativeEqualAdapter
from fea_backend.solvers.native.equal_verification import verification_report
from fea_backend.workers.runner.numerical import execute

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "examples/equal-production"
KINDS = ("axial", "settlement", "prescribed", "hinge", "mixed", "self-weight")
EXPECTED = dict(axial=0.1, settlement=1 / 6, prescribed=0.05, hinge=-0.095, mixed=0.1)
EXPECTED["self-weight"] = -0.225


def copy_file(source, destination):
    if source.resolve() != destination.resolve():
        shutil.copyfile(source, destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-directory", type=Path, required=True)
    args = parser.parse_args()
    assert not Path(fea_backend.__file__).resolve().is_relative_to(ROOT / "src")
    OUT.mkdir(parents=True, exist_ok=True)
    observations = []
    for kind in KINDS:
        sources = list(args.capture_directory.rglob(f"equal-{kind}.context.json"))
        if not sources:
            sources = list(args.capture_directory.rglob(f"{kind}.context.json"))
        assert len(sources) == 1, (kind, sources)
        context = SolveContext.model_validate_json(sources[0].read_bytes())
        source = sources[0].parent
        copy_file(sources[0], OUT / f"{kind}.context.json")
        for filename in ("raw.json", "fields.jsonl", "header.json"):
            captured_file = source / f"equal-{kind}.{filename}"
            if not captured_file.exists():
                captured_file = source / f"{kind}.database.{filename}"
            copy_file(captured_file, OUT / f"{kind}.database.{filename}")
        captured = source / f"equal-production-{kind}.json"
        if not captured.exists():
            captured = source / f"{kind}.database-observation.json"
        copy_file(captured, OUT / f"{kind}.database-observation.json")
        database_observation = json.loads(captured.read_text(encoding="utf-8"))
        for filename, key in (
            ("raw.json", "raw_artifact_checksum"),
            ("fields.jsonl", "fields_artifact_checksum"),
        ):
            checksum = (
                "sha256:"
                + hashlib.sha256((OUT / f"{kind}.database.{filename}").read_bytes()).hexdigest()
            )
            assert checksum == database_observation[key]
        assert database_observation["provenance"]["plan_hash"] == context.plan.plan_hash
        assert database_observation["attempt_id"] == str(context.attempt_id)
        assert context.plan.solver.engine == "native-equal-2d"
        with tempfile.TemporaryDirectory(
            prefix="m22-equal-replay-", dir=ROOT / ".pytest_cache"
        ) as temporary:
            path = Path(temporary).resolve()
            assert path.is_relative_to((ROOT / ".pytest_cache").resolve())
            assert not path.is_symlink() and not path.is_junction()
            directory = path / "attempt"
            header, measurements = execute(context, directory)
            assert header.quality == "passed" and measurements.exit_code == 0
            assert header.manifest.plan_id == context.plan.plan_id
            assert header.manifest.attempt_id == context.attempt_id
            for filename in ("raw.json", "fields.jsonl", "header.json"):
                shutil.copyfile(
                    directory / "output" / filename, OUT / f"{kind}.isolated.{filename}"
                )
            (OUT / f"{kind}.measurements.json").write_text(
                measurements.model_dump_json(indent=2) + "\n", encoding="utf-8"
            )
        source_path = OUT / f"{kind}.model.json"
        source_path.write_text(context.model.model_dump_json(indent=2) + "\n", encoding="utf-8")
        assert context.plan.execution is not None
        request = PlanInput(
            analysis=context.plan.request,
            solver=SolverSelection(allowed_engines=("native-equal-2d",)),
            settings=context.plan.execution.settings,
        )
        request_path = OUT / f"{kind}.plan-input.json"
        request_path.write_text(request.model_dump_json(indent=2) + "\n", encoding="utf-8")
        done = subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "fea_backend.cli",
                "solve-model",
                str(source_path),
                "--request",
                str(request_path),
                "--engine",
                "native-equal-2d",
                "--normalize",
                "--revision-id",
                str(context.plan.revision_id),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=90,
        )
        assert done.returncode == 0, (kind, done.returncode, done.stderr, done.stdout[:500])
        bundle = ResultBundle.model_validate_json(done.stdout)
        assert bundle.quality == "passed" and bundle.normalization is not None
        beam = kind in {"hinge", "self-weight"}
        row = next(
            r
            for r in bundle.fields
            if r.entity_id == "b0" and r.case_id == "c" and r.field == "nodal_translation"
        )
        observed = row.components[1 if beam else 0]
        assert observed is not None and abs(observed - EXPECTED[kind]) <= 1e-11 * max(
            abs(EXPECTED[kind]), 1e-3
        )
        if kind == "settlement":
            reverse = next(
                r
                for r in bundle.fields
                if r.entity_id == "b0" and r.case_id == "reverse" and r.field == "nodal_translation"
            )
            assert abs(reverse.components[0] - 1 / 60) < 1e-12
        if kind == "axial":
            for node, target in (("b0", -200), ("b1", 200)):
                action = next(
                    r
                    for r in bundle.fields
                    if r.entity_id == node and r.field == "constraint_force"
                )
                assert abs(action.components[0] - target) < 1e-10
        (OUT / f"{kind}.cli-bundle.json").write_text(
            bundle.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
        observations.append(
            dict(
                kind=kind,
                quality="passed",
                expected=EXPECTED[kind],
                observed=observed,
                isolated_child_exit_code=measurements.exit_code,
                cli_exit_code=done.returncode,
                frozen_plan_id=str(context.plan.plan_id),
            )
        )
    (OUT / "engine-verification.json").write_text(
        json.dumps(verification_report(NativeEqualAdapter()), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    result = dict(
        scope=(
            "Captured real database publication, six installed Windows isolated replays "
            "and six installed CLI normalizations; replays do not resubmit jobs"
        ),
        observations=observations,
        files={
            p.name: "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(OUT.iterdir())
            if p.is_file()
            and p.suffix in {".json", ".jsonl"}
            and p.name not in {"replay.json", "acceptance.json"}
        },
    )
    (OUT / "replay.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            dict(
                isolated_replays=6,
                cli_normalizations=6,
                source_directory=str(args.capture_directory),
            )
        )
    )


if __name__ == "__main__":
    main()
