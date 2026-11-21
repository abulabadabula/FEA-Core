"""Archive actual M22 connection receipts after successful regression and installed replay."""

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path
from xml.etree import ElementTree

from fea_backend.postprocessing.body import checker_hash
from fea_backend.postprocessing.version import implementation_hash as post_hash
from fea_backend.solvers.native.body import implementation_hash as body_hash

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "examples/connections"


def digest(path):
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def totals(path):
    suites = list(ElementTree.parse(path).iter("testsuite"))
    result = {
        k: sum(int(s.get(k, "0")) for s in suites)
        for k in ("tests", "failures", "errors", "skipped")
    }
    result["seconds"] = sum(float(s.get("time", "0")) for s in suites)
    assert result["tests"] > 0 and all(result[k] == 0 for k in ("failures", "errors", "skipped")), (
        result
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres-run", required=True)
    parser.add_argument("--partial-postgres-run")
    parser.add_argument("--capture-directory", type=Path, required=True)
    args = parser.parse_args()
    assert re.fullmatch(r"run-[0-9a-f]{32}", args.postgres_run)
    run = ROOT / ".pg-test" / args.postgres_run
    receipt = json.loads((run / "result.json").read_text(encoding="utf-8"))
    assert receipt["exit_code"] == 0 and not receipt["timed_out"]
    assert (
        receipt["stopped_after_tests"]
        and receipt["database_data_cleanup"] == "removed_after_success"
    )
    ordinary = ROOT / ".pytest_cache/m22-connections-ordinary.xml"
    focused = ROOT / ".pytest_cache/m22-connections-focused.xml"
    pg = run / "pytest.xml"
    ordinary_totals, pg_totals, focused_totals = totals(ordinary), totals(pg), totals(focused)
    progress = (run / "pytest.log").read_text(encoding="utf-8")
    selection = re.search(r"collected (\d+) items / (\d+) deselected / (\d+) selected", progress)
    assert selection and int(selection[3]) == pg_totals["tests"]
    successful_junit = dict(pg_totals)
    coverage = dict(single_run_all_passed=True, partial_log_passed=0)
    collected, deselected = int(selection[1]), int(selection[2])
    if args.partial_postgres_run:
        assert re.fullmatch(r"run-[0-9a-f]{32}", args.partial_postgres_run)
        partial = ROOT / ".pg-test" / args.partial_postgres_run
        partial_receipt = json.loads((partial / "result.json").read_text(encoding="utf-8"))
        assert partial_receipt["timed_out"] and partial_receipt["exit_code"] == 124
        assert partial_receipt["stopped_after_tests"] and partial_receipt["database_data_retained"]
        partial_log = (partial / "pytest.log").read_text(encoding="utf-8")
        assert not re.search(r"^tests/integration/db/.* (?:FAILED|ERROR)", partial_log, flags=re.M)
        passed = set(re.findall(r"^(tests/integration/db/\S+) PASSED", partial_log, flags=re.M))
        remaining = {
            case.get("classname").replace(".", "/") + ".py::" + case.get("name")
            for case in ElementTree.parse(pg).iter("testcase")
        }
        original = re.search(
            r"collected (\d+) items / (\d+) deselected / (\d+) selected", partial_log
        )
        assert original and not (passed & remaining)
        assert len(passed | remaining) == int(original[3])
        assert len(remaining) == successful_junit["tests"]
        assert int(selection[2]) == int(original[2]) + len(passed)
        collected, deselected = int(original[1]), int(original[2])
        pg_totals = dict(pg_totals, tests=len(passed | remaining))
        pg_totals["summary_kind"] = (
            "unique completed cases across partial log and successful remainder"
        )
        pg_totals["seconds_scope"] = (
            "successful remainder JUnit only; partial run reached 1800s budget"
        )
        coverage = dict(
            single_run_all_passed=False,
            partial_log_passed=len(passed),
            completed_remainder=len(remaining),
            partial_run=args.partial_postgres_run,
            partial_receipt=partial_receipt,
            partial_completed_case_ids=sorted(passed),
            remainder_completed_case_ids=sorted(remaining),
            remainder_selection=dict(
                collected=int(selection[1]),
                deselected=int(selection[2]),
                selected=int(selection[3]),
            ),
        )
        shutil.copyfile(partial / "result.json", OUT / "postgres-partial-result.json")
        shutil.copyfile(partial / "pytest.log", OUT / "postgres-partial.log")
    captures = sorted(args.capture_directory.rglob("connections-*.api.json"))
    assert len(captures) == 4, captures
    for capture in captures:
        data = json.loads(capture.read_text(encoding="utf-8"))
        assert data["source_unchanged"] and data["no_plan_job_artifact_result"]
        shutil.copyfile(capture, OUT / capture.name)
    for source, name in (
        (ordinary, "ordinary.junit.xml"),
        (focused, "focused.junit.xml"),
        (pg, "postgres.junit.xml"),
        (run / "result.json", "postgres-result.json"),
    ):
        shutil.copyfile(source, OUT / name)
    baseline = json.loads(
        (ROOT / "examples/body-production/acceptance.json").read_text(encoding="utf-8")
    )
    pins = dict(
        solver_implementation_hash=body_hash(),
        checker_implementation_hash=checker_hash(),
        postprocessor_implementation_hash=post_hash(),
    )
    assert all(baseline["verification_pins"][k] == v for k, v in pins.items())
    for name, value in baseline["verification_pins"]["source_hashes"].items():
        assert digest(ROOT / "src/fea_backend" / name) == value, name
    engine_hash = digest(ROOT / "src/fea_backend/solvers/pynite_adapter/engine.py")
    assert engine_hash == baseline["pynite_engine_hash"]
    sources = sorted((ROOT / "src/fea_backend").rglob("*.py"))
    hasher = hashlib.sha256()
    for path in sources:
        hasher.update(
            path.relative_to(ROOT / "src/fea_backend").as_posix().encode()
            + b"\0"
            + path.read_bytes()
            + b"\0"
        )
    replay_path = OUT / "replay.json"
    replay = json.loads(replay_path.read_text(encoding="utf-8"))
    assert len(replay["hand_reference_solves"]) == 7 and len(replay["closed_boundaries"]) == 5
    replay["files"] = {
        p.name: digest(p)
        for p in sorted(OUT.iterdir())
        if p.is_file() and p.name not in {"acceptance.json", "replay.json"}
    }
    replay_path.write_text(json.dumps(replay, indent=2) + "\n", encoding="utf-8")
    receipt = dict(
        date="2026-10-28",
        module="M22",
        status="PARTIAL",
        substage="source connection discovery and existing adapter boundary verification",
        substage_status="READY_FOR_REVIEW",
        source_files=len(sources),
        source_tree_hash="sha256:" + hasher.hexdigest(),
        pynite_engine_hash=engine_hash,
        ordinary=ordinary_totals,
        postgres=pg_totals,
        postgres_coverage=coverage,
        postgres_successful_junit=successful_junit,
        focused=focused_totals,
        postgres_collected=collected,
        postgres_deselected=deselected,
        postgres_run=args.postgres_run,
        postgres_receipt=receipt,
        postgres_scope=(
            "connection/Body/diaphragm/Equal/preprocessing/native/Pynite/Worker/plane/mesh/"
            "postprocessing selection; not full DB suite"
        ),
        new_ordinary_tests=32,
        new_database_tests=10,
        source_profiles=14,
        installed_cli_hand_reference_solves=7,
        installed_cli_closed_boundaries=5,
        new_worker_publications_claimed=False,
        real_api_observations=4,
        schemas=len(list((ROOT / "contracts").glob("*.schema.json"))),
        http_paths=len(
            json.loads((ROOT / "contracts/openapi.json").read_text(encoding="utf-8"))["paths"]
        ),
        typescript_types=len(
            re.findall(
                r"^export type ",
                (ROOT.parent / "frontend/src/lib/backend/contracts.ts").read_text(encoding="utf-8"),
                flags=re.M,
            )
        ),
        static_targets=["win32", "linux (static only)"],
        strict_mypy_source_files=len(sources),
        ruff="check/format passed: src/fea_backend, tests, scripts; 340 files",
        unintegrated_selfcode=(
            "Externally added during regression; not modified/imported/packaged/validated"
        ),
        numerical_pins_unchanged=pins,
        installed_runtime_packages=dict(base=31, full=52),
        installed_sources_equal=len(sources),
        lock_packages=len(
            re.findall(
                r"^\[\[package\]\]", (ROOT / "uv.lock").read_text(encoding="utf-8"), flags=re.M
            )
        ),
        frontend_tests=70,
        api_examples=5,
        local_frontend_build="passed (existing chunk-size advisory)",
        own_3d_m24="DEFERRED",
        spatial_mpc_enabled=False,
        shell_solid_enabled=False,
        implicit_node_merge=False,
        default_solver_allowlist=[],
        browser_rerun=False,
        early_fixture_failures=(
            "Synthetic node/case and shell element/section ID collisions corrected; "
            "expected mechanics and tolerances unchanged"
        ),
        artifacts={**replay["files"], "replay.json": digest(replay_path)},
    )
    (OUT / "acceptance.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                k: receipt[k]
                for k in (
                    "source_files",
                    "source_tree_hash",
                    "ordinary",
                    "postgres",
                    "schemas",
                    "http_paths",
                    "typescript_types",
                )
            }
        )
    )


if __name__ == "__main__":
    main()
