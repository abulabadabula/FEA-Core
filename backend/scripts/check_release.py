"""Fail-closed evidence checks. Component checks never authorize a full G1 release."""

import argparse
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
PENDING_G1 = [
    "M14 Linux numerical isolation",
    "M17 clean Windows/Linux VM installation",
    "M12 target S3 permissions",
    "M17 real TLS/proxy and cloud/OIDC target",
    "M15 large asynchronous query/export execution",
    "M36 cloud/untracked-temp retention and real-user migration acceptance",
    "project acceptance review",
]
ORDINARY = {
    "native_policy": {"test_native_policy_is_idempotent_and_legacy_engines_are_not_registered"},
    "numerical_native": {"test_tip_moment_benchmark_has_constant_moment_and_quadratic_deflection"},
    "numerical_spatial": {
        f"test_native3d_six_actions_and_reactions[{index}]" for index in range(6)
    },
    "log_security": {
        "test_log_allowlist_drops_secrets_invalid_context_and_unknown_events",
        "test_concurrent_contexts_do_not_mix",
        "test_api_server_trace_errors_and_metrics_never_contain_user_data",
        "test_stream_failure_after_headers_closes_once_and_records_abort",
    },
}
WINDOWS_ORDINARY = {
    "isolation": {
        "test_memory_limit_rejects_real_allocation",
        "test_parent_death_closes_job_and_kills_tree",
        "test_real_isolated_solve_and_provenance[native-2d]",
        "test_real_isolated_solve_and_provenance[native-3d]",
    },
}
DATABASE = {
    "lifecycle": {
        "test_scoped_gc_dry_run_age_and_exact_unpublished_file_delete",
        "test_gc_does_not_delete_an_actual_old_inflight_upload",
        "test_maintenance_share_lock_blocks_writes_but_allows_reads",
    },
    "scope": {
        "test_real_cross_tenant_and_same_tenant_other_project_are_hidden",
        "test_real_job_event_and_plan_cross_scope_visibility",
        "test_plan_hash_identity_injection_and_scope_checks",
        "test_sse_persistent_replay_reset_polling_and_scope",
    },
    "durability": {
        "test_event_history_page_does_not_stall_when_commit_follows_event_read",
        "test_real_concurrent_duplicate_submission_has_one_reservation",
        "test_real_concurrent_reapers_charge_an_expired_attempt_once",
        "test_real_expiry_retry_fence_and_strict_attempt_limit",
    },
}
WINDOWS_DATABASE = {
    "recovery": {
        "test_real_backup_restore_preserves_results_and_reanalysis_without_duplicate_charge[2]",
        "test_real_backup_restore_preserves_results_and_reanalysis_without_duplicate_charge[3]",
        "test_project_delete_during_publication_prevents_late_worker_exposure",
        "test_corrupt_dump_is_rejected_before_restore_target_mutation",
    },
    "publication": {
        "test_actual_connection_kill_rolls_back_result_and_artifacts",
        "test_lost_lease_cannot_publish",
        "test_old_attempt_cannot_overwrite_retry_result",
        "test_cancellation_during_staging_wins_without_result",
    },
    "trace_chain": {"test_trace_joins_real_http_job_and_isolated_worker_without_secrets"},
    "services": {
        "test_actual_ready_requires_matching_fresh_service_storage_and_engine_evidence",
        "test_cli_services_restart_and_actual_p1_without_cloud[2]",
        "test_cli_services_restart_and_actual_p1_without_cloud[3]",
    },
    "sdk": {
        "test_sdk_real_save_plan_idempotent_wait_slice_manifest_download[2]",
        "test_sdk_real_save_plan_idempotent_wait_slice_manifest_download[3]",
    },
}


def source_hash():
    tree = hashlib.sha256()
    source = ROOT / "src/fea_backend"
    for path in sorted(source.rglob("*.py")):
        tree.update(
            path.relative_to(source).as_posix().encode() + b"\0" + path.read_bytes() + b"\0"
        )
    return "sha256:" + tree.hexdigest()


def check_junit(path, required):
    xml = ElementTree.parse(path)
    cases = list(xml.iter("testcase"))
    if not cases or any(
        next(item.iter(tag), None) is not None
        for item in cases
        for tag in ("failure", "error", "skipped")
    ):
        raise ValueError("Failed, skipped or empty test evidence")
    suites = list(xml.iter("testsuite"))
    if any(
        int(item.attrib.get(key, 0)) for item in suites for key in ("failures", "errors", "skipped")
    ):
        raise ValueError("Failed suite evidence")
    if sum(int(item.attrib["tests"]) for item in suites) != len(cases):
        raise ValueError("JUnit totals differ from executed test cases")
    names = {
        name
        for item in cases
        for name in (item.attrib["name"], item.attrib["name"].split("[", 1)[0])
    }
    missing = {name: sorted(tests - names) for name, tests in required.items() if tests - names}
    if missing:
        raise ValueError("Required release cases missing: " + ",".join(sorted(missing)))
    return {
        "tests": len(cases),
        "failures": 0,
        "errors": 0,
        "skipped": 0,
        "evidence_hash": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest(),
        "groups": sorted(required),
    }


def build_report(ordinary=None, database=None, *, windows=False, benchmark=None, browser=False):
    if ordinary is None and database is None:
        raise ValueError("No test evidence")
    checks = {}
    if ordinary is not None:
        required = {**ORDINARY, **(WINDOWS_ORDINARY if windows else {})}
        checks["ordinary"] = check_junit(ordinary, required)
    if database is not None:
        required = {**DATABASE, **(WINDOWS_DATABASE if windows else {})}
        if browser:
            required["browser"] = {
                "test_actual_workspace_refresh_edit_sdk_api_equivalence[2]",
                "test_actual_workspace_refresh_edit_sdk_api_equivalence[3]",
            }
        checks["database"] = check_junit(database, required)
    performance = None
    if benchmark is not None:
        value = json.loads(benchmark.read_text("utf-8"))
        observations = value["observations"]
        if (
            value["schema_version"] != "fea-runtime-benchmark/1"
            or len(observations) < 4
            or {item["engine"] for item in observations} != {"native-2d", "native-3d"}
            or any(item["absolute_error"] > 1e-12 for item in observations)
        ):
            raise ValueError("Invalid benchmark evidence")
        performance = {
            "samples": len(observations),
            "concurrency": value["concurrency"],
            "p95_ms": value["p95_ms"],
            "sla": None,
            "evidence_hash": "sha256:" + hashlib.sha256(benchmark.read_bytes()).hexdigest(),
        }
    return {
        "schema_version": "fea-release-evidence/1",
        "status": "LOCAL_CHECKS_PASSED",
        "scope": "Windows local" if windows else "portable components; no Windows isolation claim",
        "source_tree_hash": source_hash(),
        "checks": checks,
        "benchmark": performance,
        "browser_verified_in_this_run": bool(browser and database),
        "g1_release_allowed": False,
        "unverified_g1": PENDING_G1,
        "later_capabilities": "remain disabled until their own numerical/security acceptance",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ordinary", type=Path)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--windows", action="store_true")
    parser.add_argument("--require-browser", action="store_true")
    parser.add_argument("--benchmark", type=Path)
    parser.add_argument("--require-g1", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        value = build_report(
            args.ordinary,
            args.database,
            windows=args.windows,
            benchmark=args.benchmark,
            browser=args.require_browser,
        )
        args.output.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError, ElementTree.ParseError):
        print(json.dumps({"code": "RELEASE_EVIDENCE_INVALID"}))
        return 2
    print(json.dumps({"status": value["status"], "g1_release_allowed": False}))
    return 2 if args.require_g1 else 0


if __name__ == "__main__":
    raise SystemExit(main())
