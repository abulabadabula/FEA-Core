"""Sanitize actual local JUnit/PG receipts. Never infer successful counts from test source."""

import argparse
import hashlib
import json
import platform
from pathlib import Path
from xml.etree import ElementTree

from fea_backend.postprocessing.version import implementation_hash

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--ordinary-junit", type=Path, required=True)
    args = parser.parse_args()
    run = args.run_dir.resolve()
    assert run.is_relative_to(ROOT / ".pg-test")
    receipt = json.loads((run / "result.json").read_text("utf-8"))
    assert receipt["exit_code"] == 0 and receipt["stopped_after_tests"]
    totals = receipt["test_totals"]
    assert totals["tests"] > 0 and all(totals[k] == 0 for k in ("failures", "errors", "skipped"))
    ordinary = ElementTree.parse(args.ordinary_junit)
    for suite in ordinary.iter("testsuite"):
        assert all(int(suite.attrib[k]) == 0 for k in ("failures", "errors", "skipped"))
    database_cases = [
        case.attrib["name"]
        for case in ElementTree.parse(run / "pytest.xml").iter("testcase")
        if case.attrib.get("classname", "").endswith(".test_workers")
    ]
    process_cases = [
        case.attrib["name"]
        for case in ordinary.iter("testcase")
        if ".reliability.workers." in case.attrib.get("classname", "")
    ]
    assert database_cases and process_cases
    source = ROOT / "src/fea_backend"
    paths = sorted(source.rglob("*.py"))
    tree = hashlib.sha256()
    for path in paths:
        tree.update(
            path.relative_to(source).as_posix().encode() + b"\0" + path.read_bytes() + b"\0"
        )
    value = {
        "suite_version": "isolated-worker-acceptance/1",
        "platform": platform.system(),
        "python": platform.python_version(),
        "postgres": receipt["runtime"],
        "scope": "Windows local database/process/storage publication; Linux and real S3 unverified",
        "full_database_suite": totals,
        "ordinary_tests": len(list(ordinary.iter("testcase"))),
        "worker_database_case_count": len(database_cases),
        "worker_database_cases": database_cases,
        "process_case_count": len(process_cases),
        "process_cases": process_cases,
        "stopped_after_tests": True,
        "local_receipt": (run / "result.json").relative_to(ROOT).as_posix(),
        "source_file_count": len(paths),
        "source_tree_hash": "sha256:" + tree.hexdigest(),
        "tree_hash_encoding": "sorted relative POSIX path + NUL + file bytes + NUL",
        "migration_hash": "sha256:"
        + hashlib.sha256(
            (ROOT / "migrations/versions/0007_atomic_results.py").read_bytes()
        ).hexdigest(),
        "pynite_kernel_hash": "sha256:"
        + hashlib.sha256((source / "solvers/pynite_adapter/engine.py").read_bytes()).hexdigest(),
        "postprocessor_implementation_hash": implementation_hash(),
    }
    (Path(__file__).parent / "acceptance.json").write_text(
        json.dumps(value, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "ordinary_tests": value["ordinary_tests"],
                "database_tests": totals["tests"],
                "source_tree_hash": value["source_tree_hash"],
            }
        )
    )


if __name__ == "__main__":
    main()
