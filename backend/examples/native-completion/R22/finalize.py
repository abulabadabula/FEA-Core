"""Audit actual Windows R22 receipts without changing historical evidence."""
import hashlib
import json
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path

backend = Path(__file__).resolve().parents[3]
root = backend.parent
out = Path(__file__).parent

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def hashes(folder, relative, pattern="*"):
    return {p.relative_to(relative).as_posix(): sha(p)
            for p in sorted(folder.rglob(pattern)) if p.is_file()}

current = hashes(backend / "src", backend, "*.py")
frontend = hashes(root / "frontend/src", root / "frontend/src")
build = hashes(root / "frontend/dist", root / "frontend/dist")
contracts = hashes(backend / "contracts", backend, "*.json")
baseline, frozen = read(out / "baseline.json"), read(out / "frozen-inputs.json")
assert frozen["backend"] == {"backend/" + k: v for k, v in current.items()}
assert frozen["frontend"] == {"frontend/src/" + k: v for k, v in frontend.items()}
assert frozen["contracts"] == {"backend/" + k: v for k, v in contracts.items()}
assert frozen["drivers"] == hashes(backend / "tests", root, "*.py")
assert frozen["scripts"] == hashes(backend / "scripts", root)
assert frozen["migrations"] == hashes(backend / "migrations", root, "*.py")
assert frozen["build"] == {"frontend/dist/" + k: v for k, v in build.items()}
for group in ("locks", "predecessor"):
    for name, value in baseline[group].items():
        assert sha(root / name) == value, name
for name, value in baseline["source"].items():
    if any(part in name for part in ("/solvers/", "/preprocessing/", "/postprocessing/")):
        assert sha(root / name) == value, name
prior = read(backend / "examples/native-completion/R10/acceptance.json")
for group in ("vendor_interface_sha256", "historical_R09_artifact_sha256"):
    for name, value in prior[group].items():
        assert sha(root / name) == value, name

native = read(out / "regression-native.json")
assert native["exit_code"] == 0 and native["native_policy_gate_passed"]
assert native["frozen_source"] and native["vendor_modules_imported"] == []
assert native["source_sha256"] == current == native["source_sha256_at_end"]
assert len(native["selected"]) == 619 and set(native["outcomes"].values()) == {"passed"}
assert read(out / "regression-runner.json")["exit_code"] == 0
assert "619 passed" in (out / "regression.log").read_text(encoding="utf-8-sig")
assert "pass 128" in (out / "frontend-final.log").read_text(encoding="utf-8-sig")
for target in ("win32", "linux"):
    assert "Success: no issues found in 282 source files" in (
        out / ("mypy-final-" + target + ".log")).read_text(encoding="utf-8-sig")
for file, expected in (("ruff-final.log", "All checks passed!"),
                       ("format-final.log", "494 files already formatted"),
                       ("contracts-final.log", "265 actual web contract types"),
                       ("build-second.log", "built in")):
    assert expected in (out / file).read_text(encoding="utf-8-sig"), file

profiles = {}
for label, log, expected in (
    ("boundaries_pins_readiness", "pg-boundaries-first.log", 4),
    ("installed_2d_services", "pg-services-2d-first.log", 1),
    ("installed_3d_services", "pg-services-3d-first.log", 1),
    ("forced_worker_recovery", "pg-forced-recovery-first.log", 1),
    ("installed_services_browser", "pg-browser-second.log", 1),
):
    content = (out / log).read_text(encoding="utf-8-sig")
    run = re.findall(r"run-[a-f0-9]{32}", content)[-1]
    folder = backend / ".pg-test" / run
    result, manifest = read(folder / "result.json"), read(folder / "native-profile.json")
    assert result["exit_code"] == 0 and not result["timed_out"] and result["stopped_after_tests"]
    assert result["test_totals"] == dict(tests=expected, failures=0, errors=0, skipped=0)
    assert result["database_data_cleanup"] == "removed_after_success"
    assert manifest["exit_code"] == 0 and manifest["frozen_source"]
    assert manifest["native_policy_gate_passed"] and manifest["vendor_modules_imported"] == []
    assert manifest["source_sha256"] == current == manifest["source_sha256_at_end"]
    destination = out / "profiles" / label
    destination.mkdir(parents=True, exist_ok=True)
    for name in ("result.json", "native-profile.json", "pytest.xml", "pytest.log"):
        shutil.copy2(folder / name, destination / name)
    profiles[label] = dict(run=run, tests=expected, runtime=result["runtime"],
                           selected=result["selected_test_paths"], test_timeout_seconds=300,
                           receipt=(destination / "result.json").relative_to(backend).as_posix())

browser = read(out / "browser-round2.json")
assert browser["status"] == "passed" and browser["external"] == browser["pageErrors"] == []
assert browser["frontend_source_sha256"] == frontend and browser["frontend_build_sha256"] == build
visual = read(out / "visual-review.json")
assert visual["reviewed"] and visual["sha256"] == sha(out / "browser-round2.png")
installed = read(out / "dependencies-installed.json")
assert installed["source_sha256"] == current and installed["vendor_modules_imported"] == []
assert installed["source_and_wheel_bytes_equal"] and installed["isolated"]
assert len(installed["migrations_sha256"]) == 13
generic = read(out / "installed-generic.log")
assert generic["installed_sources_equal"] == 282 and generic["http_paths"] == 48
assert generic["packaged_migration_head"] == "0012_result_exports"
assert generic["vendor_modules_imported"] == [] and generic["isolated_native_child"]
for file in ("process-development.log", "process-installed.log"):
    process = read(out / file)
    assert process["status"] == "passed" and process["vendor_modules_imported"] == []
    assert len(process["cases"]) == 9
    for case in process["cases"]:
        if "expected" in case:
            assert case["measurements"]["error_code"] == case["expected"]
            assert case["root_dead"]
        for key in ("grandchild_dead", "child_dead"):
            if key in case:
                assert case[key]
recovery = read(out / "forced-recovery.json")
assert recovery["status"] == "passed" and sum(recovery["reaper_recoveries"]) == 1
assert recovery["attempt_count"] == 2 and recovery["result_sets"] == 1
assert recovery["stale_fence_code"] == "JOB_OWNERSHIP_LOST"
assert recovery["absolute_error_m"] <= abs(recovery["expected_tip_m"]) * recovery["relative_tolerance"]
for dimension in (2, 3):
    service = read(out / f"services-{dimension}d.json")
    expected = -1000 * 27 / (3 * 200e9 * (8.33e-6 if dimension == 2 else 8e-6))
    assert abs(service["independent_tip_uy"] - expected) <= abs(expected) * 2e-11
    assert service["logs_have_no_credentials"] and service["service_restart_readiness"]
    assert service["doctor_services"]["status"] == "ready"
pin = read(out / "unavailable-pin.json")
assert pin["error_code"] == "PINNED_ENGINE_UNAVAILABLE" and not pin["silently_replanned"]
assert not pin["partial_result_exposed"]
boundary = read(out / "installed-boundaries.json")
assert boundary["status"] == "passed" and boundary["vendor_modules_imported"] == []
assert len(boundary["cases"]) == 5 and boundary["no_database_connection_or_install_write"]
wheel = backend / ".tools/native-completion-r22/fea_backend-0.1.0-py3-none-any.whl"
assert sha(wheel) == installed["wheel_sha256"]
value = dict(step="R22", date=datetime.now(UTC).isoformat(), status="PARTIAL",
    Windows_status="READY_FOR_REVIEW", Linux_status="NOT_IMPLEMENTED_OR_EXECUTED",
    scope="native-only Windows installed init/doctor/API/Worker/scheduler and bounded recovery",
    native_tests=619, frontend_tests=128, postgres_tests=sum(p["tests"] for p in profiles.values()),
    profiles=profiles, actual_process_probes_per_interpreter=9,
    process_interpreters=["development", "isolated noneditable installed"],
    backend_sources=len(current), frontend_sources=len(frontend), raw_contracts=len(contracts),
    web_types=265, http_paths=48, migration_head="0012_result_exports",
    source_sha256=current, source_freeze=True, vendor_modules_imported=[],
    installed_distributions=len(installed["distributions"]),
    retained_R21_evidence_files=len(baseline["predecessor"]), retained_vendor_interfaces=5,
    numerical_kernels_and_tolerances_changed=False, locks_unchanged=True,
    wheel=dict(path=wheel.relative_to(backend).as_posix(), sha256=sha(wheel)),
    recovery=recovery, browser_checks=browser["checks"],
    limits=dict(browser_seconds=180, service_transition_seconds=45, pg_seconds=300,
                native_regression_seconds=600, retry_or_numerical_budgets_increased=False),
    not_run=["actual Linux installation/isolation/recovery", "target cloud or production database",
             "TLS/reverse proxy/container deployment", "full numerical/repository roots",
             "long-session/concurrency release", "engineering-scale throughput"],
    R02_status="PARTIAL", next_step="R23 Windows", commit_push_deploy=False)
(out / "acceptance.json").write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
manifest = {p.relative_to(root).as_posix(): sha(p) for p in sorted(out.rglob("*"))
            if p.is_file() and p.name not in {"artifact-sha256.json", "hash-audit.log", "finalize.log"}}
manifest.update({p.relative_to(root).as_posix(): sha(p) for p in (
    root / "plans/native-completion-2026-11-01/implementation-notes/R22.md",
    root / "plans/native-completion-2026-11-01/EXECUTION_STATUS.md",
    root / "plans/native-completion-2026-11-01/development-log.md",
    backend / "docs/runtime.md", backend / "docs/workers.md", backend / ".env.example",
    backend / "implementation-status.md", root / "frontend/README.md",
    root / ".github/workflows/backend.yml", wheel)})
(out / "artifact-sha256.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
print(json.dumps(dict(status=value["status"], Windows_status=value["Windows_status"],
                     native_tests=619, frontend_tests=128, postgres_tests=value["postgres_tests"],
                     artifact_hashes=len(manifest))))
