"""Aggregate actual final M18 outputs without copying private logs or credentials."""

import argparse
import hashlib
import json
import platform
import runpy
import subprocess
from pathlib import Path

from fea_backend.postprocessing.version import implementation_hash

ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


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
    benchmark = ROOT / ".pytest_cache/m18-benchmark.json"
    value = gate["build_report"](
        ROOT / ".pytest_cache/m18-ordinary.xml",
        directory / "pytest.xml",
        windows=True,
        benchmark=benchmark,
        browser=True,
    )
    assert all(
        runtime["test_totals"][key] == value["checks"]["database"][key]
        for key in ("tests", "failures", "errors", "skipped")
    )
    count = len(list((ROOT / "src/fea_backend").rglob("*.py")))
    installed = {
        name: json.loads((ROOT / f".pytest_cache/m18-installed-{name}.json").read_text("utf-8-sig"))
        for name in ("base", "full")
    }
    for receipt in installed.values():
        assert receipt["installed_sources_equal"] == count
        assert receipt["packaged_migrations_without_checkout"]
        assert receipt["isolated_native_child"]
    check = subprocess.check_output(
        [
            str(args.runtime_python),
            "-c",
            "import json; from importlib.metadata import distribution; "
            "print(json.dumps(json.loads(distribution('fea-backend').read_text('direct_url.json'))"
            "['dir_info'].get('editable',False)))",
        ],
        text=True,
    )
    assert json.loads(check) is False
    cli = [
        json.loads(path.read_text("utf-8"))
        for path in args.pytest_dir.rglob("local-install/acceptance.json")
    ]
    assert sorted(item["dimension"] for item in cli) == [2, 3]
    assert all(
        item["service_restart_readiness"] and item["two_scheduler_processes"] for item in cli
    )
    previous = json.loads((ROOT / "examples/runtime/acceptance.json").read_text("utf-8"))
    kernel = digest(ROOT / "src/fea_backend/solvers/pynite_adapter/engine.py")
    postprocessor = implementation_hash()
    assert previous["pynite_kernel_hash"] == kernel
    assert previous["postprocessor_implementation_hash"] == postprocessor
    value.update(
        {
            "module": "M18",
            "module_status": "PARTIAL",
            "platform": platform.system(),
            "python": platform.python_version(),
            "postgres": runtime["runtime"],
            "database_stopped_after_tests": True,
            "source_file_count": count,
            "installed_wheel_checks": installed,
            "installed_runtime_editable": False,
            "installed_cli_cases": cli,
            "pynite_kernel_hash": kernel,
            "postprocessor_implementation_hash": postprocessor,
            "openapi_hash": digest(ROOT / "contracts/openapi.json"),
            "lock_hash": digest(ROOT / "uv.lock"),
            "test_harness_hash": digest(ROOT / "scripts/run_postgres_tests.py"),
            "benchmark_script_hash": digest(ROOT / "scripts/benchmark_runtime.py"),
            "frontend_build_hashes": {
                path.relative_to(ROOT.parent / "frontend/dist").as_posix(): digest(path)
                for path in sorted((ROOT.parent / "frontend/dist").rglob("*"))
                if path.is_file()
            },
            "ci_remote_run": False,
            "evidence_uploaded": False,
            "local_database_receipt": (directory / "result.json").relative_to(ROOT).as_posix(),
        }
    )
    (ROOT / "examples/release/benchmark.json").write_bytes(benchmark.read_bytes())
    (ROOT / "examples/release/acceptance.json").write_text(
        json.dumps(value, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "checks": value["checks"],
                "source_tree_hash": value["source_tree_hash"],
                "g1_release_allowed": False,
            }
        )
    )


if __name__ == "__main__":
    main()
