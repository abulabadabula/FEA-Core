"""Build a sanitized M15 receipt from executed suites and installed-wheel checks."""

import argparse
import hashlib
import json
import platform
from pathlib import Path
from xml.etree import ElementTree

from fea_backend.postprocessing.version import implementation_hash

ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def totals(document):
    result = {key: 0 for key in ("tests", "failures", "errors", "skipped")}
    for suite in document.iter("testsuite"):
        for key in result:
            result[key] += int(suite.attrib.get(key, 0))
    assert result["tests"] > 0
    assert all(result[key] == 0 for key in ("failures", "errors", "skipped"))
    return result


def cases(document, suffix):
    return [
        case.attrib["name"]
        for case in document.iter("testcase")
        if case.attrib.get("classname", "").endswith(suffix)
    ]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--ordinary-junit", type=Path, required=True)
    parser.add_argument("--installed-base", type=Path, required=True)
    parser.add_argument("--installed-full", type=Path, required=True)
    args = parser.parse_args()
    run = args.run_dir.resolve()
    assert run.is_relative_to(ROOT / ".pg-test")
    receipt = json.loads((run / "result.json").read_text("utf-8"))
    assert receipt["exit_code"] == 0 and receipt["stopped_after_tests"]
    database = ElementTree.parse(run / "pytest.xml")
    ordinary = ElementTree.parse(args.ordinary_junit)
    assert totals(database) == receipt["test_totals"]
    source = ROOT / "src/fea_backend"
    paths = sorted(source.rglob("*.py"))
    tree = hashlib.sha256()
    for path in paths:
        tree.update(
            path.relative_to(source).as_posix().encode() + b"\0" + path.read_bytes() + b"\0"
        )
    installed = {}
    for name, path in (("base", args.installed_base), ("pynite_s3", args.installed_full)):
        check = json.loads(path.read_text("utf-8-sig"))
        assert check["installed_sources_equal"] == len(paths)
        assert check["isolated_native_child"] and check["authenticated_job_result_stream_contracts"]
        assert not check["test_adapters_packaged"]
        installed[name] = check
    assert installed["pynite_s3"]["spatial_tip_uy"] is not None
    groups = {
        "http_contracts": cases(ordinary, ".http.test_api_contracts"),
        "database_http": cases(database, ".test_http_jobs"),
        "real_tcp": cases(database, ".test_http_streams"),
    }
    assert all(groups.values())
    value = {
        "suite_version": "http-result-acceptance/1",
        "platform": platform.system(),
        "python": platform.python_version(),
        "postgres": receipt["runtime"],
        "status": "PARTIAL",
        "verified_scope": "Windows local HTTP/TCP/PostgreSQL/isolated 2D/Pynite 3D/private files",
        "not_implemented_or_verified": [
            "asynchronous large-query/export execution (M15 step 4)",
            "Linux worker isolation (M14)",
            "target S3 environment (M12)",
            "production proxy/load acceptance and M16 frontend/SDK",
        ],
        "ordinary_suite": totals(ordinary),
        "full_database_suite": totals(database),
        "case_counts": {name: len(values) for name, values in groups.items()},
        "cases": groups,
        "stopped_after_tests": True,
        "local_receipt": (run / "result.json").relative_to(ROOT).as_posix(),
        "source_file_count": len(paths),
        "source_tree_hash": "sha256:" + tree.hexdigest(),
        "tree_hash_encoding": "sorted relative POSIX path + NUL + file bytes + NUL",
        "migration_hash": digest(ROOT / "migrations/versions/0008_query_indexes.py"),
        "openapi_hash": digest(ROOT / "contracts/openapi.json"),
        "schema_count": len(list((ROOT / "contracts").glob("*.schema.json"))),
        "openapi_path_count": len(
            json.loads((ROOT / "contracts/openapi.json").read_text())["paths"]
        ),
        "test_source_hashes": {
            name: digest(ROOT / name)
            for name in (
                "tests/contracts/http/test_api_contracts.py",
                "tests/integration/db/test_http_jobs.py",
                "tests/integration/db/test_http_streams.py",
            )
        },
        "installed_wheel_checks": installed,
        "pynite_kernel_hash": digest(source / "solvers/pynite_adapter/engine.py"),
        "postprocessor_implementation_hash": implementation_hash(),
    }
    target = Path(__file__).parent / "acceptance.json"
    target.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value[key] for key in ("case_counts", "source_tree_hash", "status")}))


if __name__ == "__main__":
    main()
