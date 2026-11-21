"""Build the M17 local-runtime receipt from completed, real acceptance outputs."""

import argparse
import hashlib
import json
import platform
import subprocess
from pathlib import Path
from xml.etree import ElementTree

from fea_backend.postprocessing.version import implementation_hash

ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def totals(path):
    xml = ElementTree.parse(path)
    counts = {
        key: sum(int(item.attrib.get(key, 0)) for item in xml.iter("testsuite"))
        for key in ("tests", "failures", "errors", "skipped")
    }
    assert counts["tests"] > 0 and not any(counts[key] for key in ("failures", "errors", "skipped"))
    return counts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--pytest-dir", type=Path, required=True)
    parser.add_argument("--runtime-python", type=Path, required=True)
    args = parser.parse_args()
    run = args.run_dir.resolve()
    assert run.is_relative_to(ROOT / ".pg-test")
    receipt = json.loads((run / "result.json").read_text())
    assert receipt["exit_code"] == 0 and receipt["stopped_after_tests"]
    assert receipt["test_totals"] == totals(run / "pytest.xml")
    cli = [
        json.loads(path.read_text("utf-8"))
        for path in args.pytest_dir.rglob("local-install/acceptance.json")
    ]
    assert sorted(item["dimension"] for item in cli) == [2, 3]
    assert all(
        item["service_restart_readiness"] and item["two_scheduler_processes"] for item in cli
    )
    command = [
        str(args.runtime_python),
        "-c",
        "import json,fea_backend; from importlib.metadata import distribution; "
        "d=distribution('fea-backend'); "
        "print(json.dumps({'file':fea_backend.__file__,'editable':"
        "json.loads(d.read_text('direct_url.json'))['dir_info'].get('editable',False)}))",
    ]
    installed_info = json.loads(subprocess.check_output(command, text=True))
    assert not installed_info["editable"]
    source = ROOT / "src/fea_backend"
    assert Path(installed_info["file"]).parent != source.resolve()
    installed = {
        name: json.loads((ROOT / f".pytest_cache/m17-installed-{name}.json").read_text("utf-8-sig"))
        for name in ("base", "full")
    }
    paths = sorted(source.rglob("*.py"))
    for item in installed.values():
        assert item["installed_sources_equal"] == len(paths)
        assert item["packaged_migrations_without_checkout"]
        assert item["packaged_migration_head"] == "0009_runtime_services"
    tree = hashlib.sha256()
    for path in paths:
        tree.update(
            path.relative_to(source).as_posix().encode() + b"\0" + path.read_bytes() + b"\0"
        )
    xml = ElementTree.parse(run / "pytest.xml")
    cases = {
        name: [
            item.attrib["name"]
            for item in xml.iter("testcase")
            if item.attrib.get("classname", "").endswith(suffix)
        ]
        for name, suffix in (
            ("cli_services", ".test_deployment"),
            ("service_faults", ".test_runtime_health"),
            ("sdk_tcp", ".test_sdk"),
            ("built_workspaces", ".test_web_workspace"),
        )
    }
    assert [len(cases[key]) for key in cases] == [3, 2, 5, 2]
    value = {
        "suite_version": "local-runtime-acceptance/1",
        "status": "PARTIAL",
        "platform": platform.system(),
        "python": platform.python_version(),
        "postgres": receipt["runtime"],
        "verified_scope": "Installed API/worker/schedulers, PostgreSQL, real 2D/Pynite jobs",
        "ordinary_suite": totals(ROOT / ".pytest_cache/m17-ordinary.xml"),
        "full_database_suite": receipt["test_totals"],
        "cases": cases,
        "installed_cli_cases": cli,
        "installed_wheel_checks": installed,
        "installed_runtime_editable": False,
        "schema_head": "0009_runtime_services",
        "source_file_count": len(paths),
        "source_tree_hash": "sha256:" + tree.hexdigest(),
        "pynite_kernel_hash": digest(source / "solvers/pynite_adapter/engine.py"),
        "postprocessor_implementation_hash": implementation_hash(),
        "migration_hash": digest(ROOT / "migrations/versions/0009_runtime_services.py"),
        "openapi_hash": digest(ROOT / "contracts/openapi.json"),
        "local_receipt": (run / "result.json").relative_to(ROOT).as_posix(),
        "stopped_after_tests": True,
        "unverified": [
            "Linux worker isolation",
            "clean Windows/Linux VM installation",
            "real reverse proxy/TLS",
            "nonproduction cloud/provider/OIDC/S3 target",
            "container image build and pinned base digest",
            "M36 backup/restore",
        ],
    }
    (ROOT / "examples/runtime/acceptance.json").write_text(
        json.dumps(value, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "ordinary": value["ordinary_suite"],
                "database": value["full_database_suite"],
                "source_tree_hash": value["source_tree_hash"],
            }
        )
    )


if __name__ == "__main__":
    main()
