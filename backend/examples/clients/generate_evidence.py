"""Sanitize executed M16 JUnit/install/browser receipts into a reviewable artifact."""

import argparse
import hashlib
import json
import platform
from pathlib import Path
from xml.etree import ElementTree

from fea_backend.postprocessing.version import implementation_hash

ROOT = Path(__file__).resolve().parents[2]


def totals(path):
    xml = ElementTree.parse(path)
    counts = {
        key: sum(int(s.attrib.get(key, 0)) for s in xml.iter("testsuite"))
        for key in ("tests", "failures", "errors", "skipped")
    }
    assert counts["tests"] > 0 and not any(counts[key] for key in ("failures", "errors", "skipped"))
    return counts


def digest(path):
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--browser-dir", type=Path, required=True)
    args = parser.parse_args()
    run = args.run_dir.resolve()
    assert run.is_relative_to(ROOT / ".pg-test")
    receipt = json.loads((run / "result.json").read_text("utf-8"))
    assert receipt["exit_code"] == 0 and receipt["stopped_after_tests"]
    assert totals(run / "pytest.xml") == receipt["test_totals"]
    browser = [json.loads(path.read_text()) for path in args.browser_dir.rglob("browser.json")]
    assert sorted(item["dimension"] for item in browser) == [2, 3]
    for item in browser:
        assert item["refreshRequiredReauthentication"] and item["editedModelRetainedFrozenResult"]
        assert item["repeatedSaveRetainedFrozenResult"] and not item["storageContainsCredential"]
        assert not item["pageErrors"]
    installed = {
        name: json.loads((ROOT / f".pytest_cache/m16-installed-{name}.json").read_text("utf-8-sig"))
        for name in ("sdk", "full")
    }
    source = ROOT / "src/fea_backend"
    paths = sorted(source.rglob("*.py"))
    tree = hashlib.sha256()
    for path in paths:
        tree.update(
            path.relative_to(source).as_posix().encode() + b"\0" + path.read_bytes() + b"\0"
        )
    assert all(item["installed_sources_equal"] == len(paths) for item in installed.values())
    assert installed["full"]["spatial_tip_uy"] is not None
    database = ElementTree.parse(run / "pytest.xml")
    groups = {
        name: [
            case.attrib["name"]
            for case in database.iter("testcase")
            if case.attrib.get("classname", "").endswith(suffix)
        ]
        for name, suffix in (("sdk_tcp", ".test_sdk"), ("built_workspaces", ".test_web_workspace"))
    }
    assert len(groups["sdk_tcp"]) == 5 and len(groups["built_workspaces"]) == 2
    value = {
        "suite_version": "sdk-web-acceptance/1",
        "platform": platform.system(),
        "python": platform.python_version(),
        "postgres": receipt["runtime"],
        "verified_scope": "Windows local built 2D/3D frontend, SDK, TCP API, RLS, isolated workers",
        "ordinary_suite": totals(ROOT / ".pytest_cache/m16-ordinary.xml"),
        "full_database_suite": receipt["test_totals"],
        "database_cases": groups,
        "browser_acceptance": sorted(browser, key=lambda item: item["dimension"]),
        "installed_wheel_checks": installed,
        "source_file_count": len(paths),
        "source_tree_hash": "sha256:" + tree.hexdigest(),
        "tree_hash_encoding": "sorted relative POSIX path + NUL + file bytes + NUL",
        "pynite_kernel_hash": digest(source / "solvers/pynite_adapter/engine.py"),
        "postprocessor_implementation_hash": implementation_hash(),
        "generated_web_types_hash": digest(ROOT.parent / "frontend/src/lib/backend/contracts.ts"),
        "frontend_local_build_files": {
            path.relative_to(ROOT.parent / "frontend/dist").as_posix(): digest(path)
            for path in sorted((ROOT.parent / "frontend/dist").rglob("*"))
            if path.is_file()
        },
        "browser_driver_hash": digest(ROOT / "scripts/browser_acceptance.mjs"),
        "openapi_hash": digest(ROOT / "contracts/openapi.json"),
        "schema_count": len(list((ROOT / "contracts").glob("*.schema.json"))),
        "local_receipt": (run / "result.json").relative_to(ROOT).as_posix(),
        "stopped_after_tests": receipt["stopped_after_tests"],
        "not_verified": [
            "live Supabase/OIDC target",
            "Linux process isolation",
            "target S3 environment",
            "large asynchronous query/export execution",
            "production hosting/readiness",
        ],
    }
    (ROOT / "examples/clients/acceptance.json").write_text(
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
