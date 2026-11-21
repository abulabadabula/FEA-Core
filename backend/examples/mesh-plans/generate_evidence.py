"""Actual mesh-backed plans, installed isolated replays and complete local receipts."""

import argparse
import hashlib
import json
import re
import runpy
import shutil
import subprocess
import tempfile
from pathlib import Path
from xml.etree import ElementTree

from fea_backend.domain.execution import SolveContext
from fea_backend.postprocessing.plane import checker_hash
from fea_backend.postprocessing.version import implementation_hash as post_hash
from fea_backend.preprocessing.meshing import implementation_hash as mesh_hash
from fea_backend.solvers.native.plane import implementation_hash as solver_hash

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
PREFIX = "m21-binding"
HELPERS = runpy.run_path(str(ROOT / "examples/plane-freezing/generate_evidence.py"))
digest, junit, node_receipt = (HELPERS[k] for k in ("digest", "junit", "node_receipt"))


def save(name, value):
    (HERE / name).write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def success(directory):
    assert directory.parent == (ROOT / ".pg-test").resolve()
    receipt = json.loads((directory / "result.json").read_text("utf-8"))
    assert receipt["exit_code"] == 0 and not receipt["timed_out"]
    assert receipt["stopped_after_tests"] and not receipt["database_data_retained"]
    assert receipt["database_data_cleanup"] == "removed_after_success"
    assert not (directory / "data").exists()
    return junit(directory / "pytest.xml")


def replays(runtime, pytest_dir):
    scratch = (ROOT / ".pytest_cache").resolve()
    assert scratch.is_relative_to(ROOT.resolve())
    contexts = sorted(pytest_dir.rglob("mesh-plan-*.context.json"))
    assert len(contexts) == 6
    observed = []
    script = """
import json,sys
from pathlib import Path
from fea_backend.domain.execution import SolveContext
from fea_backend.workers.runner.numerical import execute
context=SolveContext.model_validate_json(Path(sys.argv[1]).read_bytes())
header,measurements=execute(context,Path(sys.argv[2]))
Path(sys.argv[3]).write_text(json.dumps(dict(header=header.model_dump(mode='json'),
    measurements=measurements.model_dump(mode='json'))),encoding='utf-8')
"""
    for path in contexts:
        name = path.name.removeprefix("mesh-plan-").removesuffix(".context.json")
        context = SolveContext.model_validate_json(path.read_bytes())
        assert context.mesh is not None and context.plan.execution.mesh is not None
        saved = HERE / f"{name}.context.json"
        saved.write_text(context.model_dump_json(indent=2) + "\n", encoding="utf-8")
        with tempfile.TemporaryDirectory(prefix="mesh-replay-", dir=scratch) as td:
            private = Path(td).resolve()
            assert private.parent == scratch
            receipt = private / "receipt.json"
            output = private / "solve"
            subprocess.run(
                [str(runtime), "-I", "-c", script, str(saved), str(output), str(receipt)],
                cwd=ROOT,
                check=True,
                timeout=120,
            )
            actual = json.loads(receipt.read_text("utf-8"))
            metadata = actual["header"]["normalization"]
            assert actual["header"]["quality"] == "passed"
            assert actual["measurements"]["exit_code"] == 0
            assert actual["measurements"]["error_code"] is None
            assert metadata["mesh"] == context.plan.execution.mesh.model_dump(mode="json")
            assert metadata["revision_hash"] == context.plan.revision_hash
            assert metadata["compiled_hash"] == context.mesh.compiled_hash
            assert actual["header"]["field_rows"] > 0
            for filename in ("raw.json", "fields.jsonl", "header.json"):
                shutil.copyfile(output / "output" / filename, HERE / f"{name}.{filename}")
            save(f"{name}.measurements.json", actual["measurements"])
            observed.append(
                dict(
                    name=name,
                    plan_hash=context.plan.plan_hash,
                    mesh_hash=context.mesh.mesh_hash,
                    artifact_id=str(context.plan.execution.mesh.artifact_id),
                    artifact_checksum=context.plan.execution.mesh.checksum,
                    source_revision_hash=context.plan.revision_hash,
                    analysis_model_hash=context.plan.execution.mesh.analysis_model_hash,
                    compiled_hash=context.mesh.compiled_hash,
                    field_rows=actual["header"]["field_rows"],
                    quality="passed",
                    exit_code=0,
                    execution="installed isolated numerical child with Windows Job Object limits",
                    database_published=False,
                    checksums={
                        suffix: digest(HERE / f"{name}.{suffix}")
                        for suffix in (
                            "context.json",
                            "raw.json",
                            "fields.jsonl",
                            "header.json",
                            "measurements.json",
                        )
                    },
                )
            )
    return observed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--early-run-dir", type=Path, required=True)
    parser.add_argument("--pytest-dir", type=Path, required=True)
    parser.add_argument("--runtime-python", type=Path, required=True)
    args = parser.parse_args()
    run, early = args.run_dir.resolve(), args.early_run_dir.resolve()
    database, targeted = success(run), success(early)
    ordinary = junit(ROOT / f".pytest_cache/{PREFIX}-ordinary.xml")
    focused = junit(ROOT / f".pytest_cache/{PREFIX}-focused.xml")
    assert (ordinary["tests"], focused["tests"], database["tests"], targeted["tests"]) == (
        1066,
        376,
        100,
        16,
    )
    assert (
        len([c for c in ordinary["cases"] if c["class_name"].endswith("meshing.test_binding")])
        == 25
    )
    assert len([c for c in database["cases"] if c["class_name"].endswith("test_mesh_plans")]) == 16
    log = (run / "pytest.log").read_text("utf-8")
    selection = re.search(r"collected (\d+) items / (\d+) deselected / (\d+) selected", log)
    assert selection and tuple(map(int, selection.groups())) == (300, 200, 100)
    assert "Windows fatal exception" not in log
    records = [
        json.loads(p.read_text("utf-8"))
        for p in sorted(args.pytest_dir.rglob("mesh-plan-*.observation.json"))
    ]
    assert len(records) == 6 and sum(not r["kind"] for r in records) == 4
    assert all(
        r["mesh_consumed_by_plan"]
        and not r["new_revision_created"]
        and r["source_revision_unchanged"]
        and r["sdk_asgi"]
        and r["foreign_tenant_rejected"]
        and r["quality"] == "passed"
        and r["child_exit_code"] == 0
        for r in records
    )
    assert any(
        r["newer_mesh_did_not_replace_frozen_input"] and r["envelopes"] == r["fields"]
        for r in records
    )
    installed = {
        name: json.loads(
            (ROOT / f".pytest_cache/{PREFIX}-installed-{name}.json").read_text("utf-8-sig")
        )
        for name in ("base", "full")
    }
    sources = sorted((ROOT / "src/fea_backend").rglob("*.py"))
    assert len(sources) == 177 and all(
        v["installed_sources_equal"] == 177
        and v["isolated_native_child"]
        and v["packaged_migrations_without_checkout"]
        for v in installed.values()
    )
    tree = hashlib.sha256()
    for path in sources:
        tree.update(
            path.relative_to(ROOT / "src/fea_backend").as_posix().encode()
            + b"\0"
            + path.read_bytes()
            + b"\0"
        )
    initial = list(
        ElementTree.parse(ROOT / f".pytest_cache/{PREFIX}-focused-initial.xml").iter("testcase")
    )
    assert len(initial) == 25 and sum(c.find("failure") is not None for c in initial) == 1
    failures = []
    for directory, expected, reason in (
        (
            "run-b913a526e9e34b349c54b159359dfdd1",
            3221225477,
            "native Windows access violation; incomplete JUnit; root cause unconfirmed",
        ),
        (
            "run-e59ea716af6542b7bb2ebed3ef1c545a",
            1,
            "11 passed / 1 failed before -x stop: nonexistent results-list test assumption",
        ),
        (
            "run-31626af5ab7043fb8b88b4baba887e66",
            1,
            "4 passed / 1 failed: heartbeat cancellation won the documented settlement race",
        ),
    ):
        directory = ROOT / ".pg-test" / directory
        value = json.loads((directory / "result.json").read_text("utf-8"))
        assert value["exit_code"] == expected and value["stopped_after_tests"]
        assert value["database_data_retained"]
        failures.append(
            dict(
                run=directory.relative_to(ROOT).as_posix(),
                receipt_checksum=digest(directory / "result.json"),
                log_checksum=digest(directory / "pytest.log"),
                exit_code=expected,
                test_totals=value["test_totals"],
                stopped=True,
                data_retained=True,
                reason=reason,
            )
        )
    old = json.loads((ROOT / "examples/generated-mesh/acceptance.json").read_text("utf-8"))
    pynite = digest(ROOT / "src/fea_backend/solvers/pynite_adapter/engine.py")
    assert pynite == old["pynite_engine_hash"]
    assert post_hash() != old["shared_postprocessor_hash"]
    for target in ("windows", "linux"):
        assert "Success: no issues found in 177 source files" in (
            ROOT / f".pytest_cache/{PREFIX}-mypy-{target}.log"
        ).read_text("utf-8-sig")
    assert "All checks passed!" in (ROOT / f".pytest_cache/{PREFIX}-ruff.log").read_text(
        "utf-8-sig"
    )
    assert "already formatted" in (ROOT / f".pytest_cache/{PREFIX}-format.log").read_text(
        "utf-8-sig"
    )
    build = ROOT / f".pytest_cache/{PREFIX}-build.log"
    assert "built in" in build.read_text("utf-8-sig")
    web = ROOT.parent / "frontend/src/lib/backend/contracts.ts"
    assert len(re.findall(r"^export type ", web.read_text("utf-8"), re.M)) == 191
    save(
        "acceptance.json",
        dict(
            substage="M21 frozen mesh plans, original revision execution and FE source results",
            module_status="PARTIAL",
            substage_status="READY_FOR_REVIEW",
            ordinary=ordinary,
            focused=focused,
            postgres=dict(
                **database,
                collected=300,
                selected=100,
                deselected=200,
                browser_cases_not_collected=2,
                full_database_suite=False,
                browser_run=False,
                scope=(
                    "mesh/plans, preprocessing/artifacts, postprocessing, native/Pynite and Workers"
                ),
            ),
            postgres_run=run.relative_to(ROOT).as_posix(),
            postgres_receipt_checksum=digest(run / "result.json"),
            targeted_postgres=dict(
                **targeted,
                run=early.relative_to(ROOT).as_posix(),
                receipt_checksum=digest(early / "result.json"),
            ),
            successful_database_data_removed=True,
            failed_runs=failures,
            initial_numerical=dict(
                tests=25,
                passed=24,
                failed=1,
                reason="envelope fixture omitted requested case:2; existing rejection retained",
                junit_checksum=digest(ROOT / f".pytest_cache/{PREFIX}-focused-initial.xml"),
            ),
            database_observations=records,
            installed_replays=replays(args.runtime_python.resolve(), args.pytest_dir),
            installed=installed,
            frontend=node_receipt(ROOT / f".pytest_cache/{PREFIX}-frontend.log", 70),
            api_examples=node_receipt(ROOT / f".pytest_cache/{PREFIX}-api-example.log", 5),
            local_build_log_checksum=digest(build),
            source_files=177,
            source_tree_hash="sha256:" + tree.hexdigest(),
            source_hash_algorithm="sorted package-relative POSIX path + NUL + bytes + NUL",
            mesh_implementation_hash=mesh_hash(),
            solver_implementation_hash=solver_hash(),
            checker_implementation_hash=checker_hash(),
            shared_postprocessor_hash=post_hash(),
            postprocessor_pin_changed_for_mesh_wiring=True,
            pynite_engine_hash=pynite,
            dependency_lock_checksum=digest(ROOT / "uv.lock"),
            generated_typescript_types=191,
            generated_typescript_checksum=digest(web),
            openapi_checksum=digest(ROOT / "contracts/openapi.json"),
            http_paths=len(
                json.loads((ROOT / "contracts/openapi.json").read_text("utf-8"))["paths"]
            ),
            domain_schemas=len(list((ROOT / "contracts").glob("*.schema.json"))),
            verification_sources={
                name: digest(ROOT / name)
                for name in (
                    "tests/numerical/meshing/test_binding.py",
                    "tests/integration/db/test_mesh_plans.py",
                    "tests/integration/db/test_workers.py",
                    "tests/integration/db/test_analysis_plans.py",
                )
            },
            static_check_logs={
                name: digest(ROOT / f".pytest_cache/{PREFIX}-{name}.log")
                for name in ("ruff", "format", "mypy-windows", "mypy-linux")
            },
            pending_M21=[
                "compatible boundary-member subdivision at geometry/load/section discontinuities"
            ],
            unverified=[
                "native Windows access violation root cause",
                "Linux actual isolation",
                "target cloud",
            ],
            M24="DEFERRED; PyniteFEA 3.2.0 unchanged",
            gate_G1=False,
            gate_G2=False,
        ),
    )


if __name__ == "__main__":
    main()
