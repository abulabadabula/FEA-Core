"""Bind final local M36 checks without publishing private archives, logs or credentials."""

import argparse
import hashlib
import json
import platform
import re
import runpy
import subprocess
from pathlib import Path
from xml.etree import ElementTree

from fea_backend.postprocessing.version import implementation_hash

ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def node_receipt(path, count):
    output = path.read_text("utf-8-sig")
    for name, expected in (
        ("tests", count),
        ("pass", count),
        ("fail", 0),
        ("cancelled", 0),
        ("skipped", 0),
        ("todo", 0),
    ):
        values = re.findall(rf"^.*?\b{name} (\d+)\s*$", output, re.MULTILINE)
        assert values == [str(expected)], (path.name, name)
    return {"tests": count, "failures": 0, "skipped": 0, "evidence_hash": digest(path)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--pytest-dir", type=Path, required=True)
    parser.add_argument("--runtime-python", type=Path, required=True)
    args = parser.parse_args()
    directory = args.run_dir.resolve()
    assert directory.is_relative_to(ROOT / ".pg-test")
    runtime = json.loads((directory / "result.json").read_text("utf-8"))
    assert runtime["exit_code"] == 0 and not runtime["timed_out"]
    assert runtime["stopped_after_tests"]
    gate = runpy.run_path(str(ROOT / "scripts/check_release.py"))
    ordinary = ROOT / ".pytest_cache/m36-ordinary.xml"
    database = directory / "pytest.xml"
    value = gate["build_report"](ordinary, database, windows=True, browser=True)
    assert value["checks"]["ordinary"]["tests"] == 646
    assert value["checks"]["database"]["tests"] == 224
    assert all(
        runtime["test_totals"][key] == value["checks"]["database"][key]
        for key in ("tests", "failures", "errors", "skipped")
    )
    for name, path in (("ordinary", ordinary), ("database", database)):
        value["checks"][name]["elapsed_seconds"] = sum(
            float(item.attrib["time"]) for item in ElementTree.parse(path).iter("testsuite")
        )
        value["checks"][name]["elapsed_seconds_source"] = "JUnit testsuite.time"
    count = len(list((ROOT / "src/fea_backend").rglob("*.py")))
    installed = {
        name: json.loads((ROOT / f".pytest_cache/m36-installed-{name}.json").read_text("utf-8-sig"))
        for name in ("base", "full")
    }
    for receipt in installed.values():
        assert receipt["installed_sources_equal"] == count == 148
        assert receipt["packaged_migration_head"] == "0010_lifecycle"
        assert receipt["packaged_migrations_without_checkout"] and receipt["isolated_native_child"]
    metadata = json.loads(
        subprocess.check_output(
            [
                str(args.runtime_python),
                "-c",
                "import json,sys; from pathlib import Path; "
                "from importlib.metadata import distribution; "
                "d=distribution('fea-backend'); f=list(d.files); "
                "s=Path(sys.argv[1]); installed=d.locate_file('fea_backend'); "
                "sources=list(s.rglob('*.py')); "
                "equal=sum(p.read_bytes()==(installed/p.relative_to(s)).read_bytes() "
                "for p in sources); "
                "print(json.dumps(dict(editable=json.loads(d.read_text('direct_url.json'))"
                "['dir_info'].get('editable',False), "
                "test_files=sum(str(p).startswith('tests/') for p in f), "
                "bytecode_files=sum(str(p).endswith('.pyc') for p in f), "
                "source_files_equal=equal, "
                "pynite=distribution('pynitefea').version)))",
                str(ROOT / "src/fea_backend"),
            ],
            text=True,
        )
    )
    assert metadata == dict(
        editable=False, test_files=0, bytecode_files=0, source_files_equal=148, pynite="3.2.0"
    )
    recoveries = [
        json.loads(path.read_text("utf-8"))
        for path in args.pytest_dir.rglob("recovery-acceptance.json")
    ]
    recoveries.sort(key=lambda item: item["dimension"])
    assert [item["dimension"] for item in recoveries] == [2, 3]
    for item in recoveries:
        assert item["objects"] == 3 and item["old_token_rejected"]
        assert item["backup_seconds"] > 0 and item["restore_seconds"] > 0
        assert item["preserved_job"] != item["recomputed_job"]
        inertia = 8.33e-6 if item["dimension"] == 2 else 8e-6
        expected = -1000 * 3**3 / (3 * 200e9 * inertia)
        assert abs(item["independent_tip_uy"] - expected) < 1e-12
    services = [
        json.loads(path.read_text("utf-8"))
        for path in args.pytest_dir.rglob("local-install/acceptance.json")
    ]
    assert sorted(item["dimension"] for item in services) == [2, 3]
    assert all(item["service_restart_readiness"] for item in services)
    previous = json.loads((ROOT / "examples/release/acceptance.json").read_text("utf-8"))
    kernel = digest(ROOT / "src/fea_backend/solvers/pynite_adapter/engine.py")
    postprocessor = implementation_hash()
    assert kernel == previous["pynite_kernel_hash"]
    assert postprocessor == previous["postprocessor_implementation_hash"]
    baseline = ROOT / ".venv-m17-installed/Lib/site-packages/fea_backend"
    numerical = [
        path
        for folder in ("solvers", "preprocessing", "postprocessing")
        for path in (ROOT / "src/fea_backend" / folder).rglob("*.py")
    ]
    assert len(numerical) == 27
    assert all(
        path.read_bytes() == (baseline / path.relative_to(ROOT / "src/fea_backend")).read_bytes()
        for path in numerical
    )
    value.update(
        module="M36",
        module_status="PARTIAL",
        local_substage_status="READY_FOR_REVIEW",
        platform=platform.system(),
        python=platform.python_version(),
        postgres=runtime["runtime"],
        database_stopped_after_tests=True,
        source_file_count=count,
        schema_count=len(list((ROOT / "contracts").glob("*.schema.json"))),
        http_path_count=len(json.loads((ROOT / "contracts/openapi.json").read_text())["paths"]),
        installed_wheel_checks=installed,
        installed_runtime_metadata=metadata,
        recovery_cases=recoveries,
        unchanged_numerical_source_files=len(numerical),
        pynite_kernel_hash=kernel,
        postprocessor_implementation_hash=postprocessor,
        openapi_hash=digest(ROOT / "contracts/openapi.json"),
        migration_hash=digest(ROOT / "migrations/versions/0010_lifecycle.py"),
        lock_hash=digest(ROOT / "uv.lock"),
        test_harness_hash=digest(ROOT / "scripts/run_postgres_tests.py"),
        frontend_checks=node_receipt(ROOT / ".pytest_cache/m36-frontend.log", 70),
        api_example_checks=node_receipt(ROOT / ".pytest_cache/m36-api-example.log", 5),
        frontend_build_hashes={
            path.relative_to(ROOT.parent / "frontend/dist").as_posix(): digest(path)
            for path in sorted((ROOT.parent / "frontend/dist").rglob("*"))
            if path.is_file()
        },
        rpo_target_seconds=None,
        rto_target_seconds=None,
        timing_scope="synthetic small-model preparation; excludes startup, review and reanalysis",
        ci_remote_run=False,
        evidence_uploaded=False,
        local_database_receipt=(directory / "result.json").relative_to(ROOT).as_posix(),
        remaining_lifecycle_scope=[
            "target S3/cloud and Linux recovery",
            "untracked upload/work files and future study/cache retention",
            "real-user Supabase/JSON cutover rehearsal",
            "large datasets and operator RPO/RTO targets",
            "WAL/PITR, encryption/signatures, off-site custody and automatic backup rotation",
        ],
        known_runtime_observation=(
            "An earlier full attempt ended with Windows 0xc0000005 in python312.dll; "
            "root cause remains unconfirmed. A successful rerun does not identify the cause. "
            "See implementation-notes/M36.md; the incomplete run is not passing evidence."
        ),
    )
    assert value["schema_count"] == 111 and value["http_path_count"] == 36
    output = ROOT / "examples/recovery/acceptance.json"
    output.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"checks": value["checks"], "source_tree_hash": value["source_tree_hash"]}))


if __name__ == "__main__":
    main()
