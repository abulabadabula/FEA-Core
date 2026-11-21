"""Audit real R24 receipts; preserve predecessor evidence and all failed rounds."""
import hashlib
import json
import re
import shutil
from pathlib import Path
from xml.etree import ElementTree

backend = Path(__file__).resolve().parents[3]
root = backend.parent
out = Path(__file__).parent

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

baseline = read(out / "baseline.json")
frozen = read(out / "frozen-inputs.json")
for group, items in frozen.items():
    for relative, expected in items.items():
        assert sha(root / relative) == expected, (group, relative)
for relative, expected in baseline["predecessor"].items():
    assert sha(root / relative) == expected, relative
assert baseline["locks"] == frozen["locks"]
expected_sources = {path.removeprefix("backend/"): value
                    for path, value in frozen["backend"].items()}

def native(path):
    value = read(path)
    assert value["exit_code"] == 0 and value["native_policy_gate_passed"]
    assert value["platform"] == "win32" and value["frozen_source"]
    assert value["vendor_modules_imported"] == [] and value["collection_errors"] == []
    assert value["source_sha256"] == expected_sources == value["source_sha256_at_end"]
    return value

ordinary = native(out / "regression-native.json")
assert len(ordinary["selected"]) == 624
assert set(ordinary["outcomes"].values()) == {"passed"}
ordinary_runner = read(out / "regression-runner.json")
assert ordinary_runner["exit_code"] == 0 and not ordinary_runner["timed_out"]
assert ordinary_runner["timeout_seconds"] == 600

rounds = {
    "gc_before_setup": ("pg-gc-before.log", False),
    "gc_before_bug": ("pg-gc-before-second.log", False),
    "gc_after": ("pg-gc-after.log", True),
    "recovery_first_driver": ("pg-recovery-first.log", False),
    "recovery_final": ("pg-recovery-second.log", True),
    "browser_before_fix": ("pg-browser-before.log", False),
    "final_retention_legacy_browser": ("pg-final.log", True),
}
profiles, selected, executions = {}, set(), 0
for label, (log, passed) in rounds.items():
    match = re.search(r"test database: (fea_test_[a-f0-9]+)", (out / log).read_text())
    assert match, log
    candidates = [path for path in (backend / ".pg-test").glob("run-*/result.json")
                  if read(path)["database"] == match.group(1)]
    assert len(candidates) == 1, label
    result = read(candidates[0])
    directory = candidates[0].parent
    destination = out / "profiles" / label
    destination.mkdir(parents=True, exist_ok=True)
    for name in ("result.json", "pytest.xml", "native-profile.json", "pytest.log"):
        assert (directory / name).is_file(), (label, name)
        shutil.copy2(directory / name, destination / name)
    xml = ElementTree.parse(directory / "pytest.xml")
    seconds = sum(float(s.attrib["time"]) for s in xml.iter("testsuite"))
    if passed:
        assert result["exit_code"] == 0 and not result["timed_out"]
        assert result["stopped_after_tests"] and result["database_data_cleanup"] == "removed_after_success"
        assert not result["database_data_retained"]
        assert result["test_timeout_seconds"] == 300
        assert result["periodic_traceback_mode"] == "python-gil-frames"
        assert all(result["test_totals"][key] == 0 for key in ("failures", "errors", "skipped"))
        report = native(directory / "native-profile.json")
        selected.update(report["selected"])
        executions += len(report["selected"])
    else:
        assert result["exit_code"] != 0 and result["stopped_after_tests"]
        assert result["database_data_retained"]
    profiles[label] = dict(passed=passed, totals=result["test_totals"], seconds=seconds,
                           stopped=result["stopped_after_tests"],
                           data_retained=result["database_data_retained"],
                           receipt=(destination / "result.json").relative_to(backend).as_posix())
assert executions == 32 and len(selected) == 31

frontend = (out / "frontend-final.log").read_text(encoding="utf-8")
assert re.search(r"tests 128", frontend) and re.search(r"pass 128", frontend)
assert re.search(r"fail 0", frontend) and "built in" in frontend
browser = read(out / "restored-browser.json")
assert browser["status"] == "passed" and browser["external"] == browser["pageErrors"] == []
assert len(browser["checks"]) == 3
for filename in ("roundtrip-2d.json", "roundtrip-3d.json", "roundtrip-mesh.json", "roundtrip-3d-browser.json"):
    value = read(out / filename)
    assert value["status"] == "passed" and value["source_unchanged"]
    assert value["original_credentials_rejected"] and value["pending_export_authority_rejected"]
    assert value["tombstone_downloads_hidden"]
    assert value["references"]["export_outputs"] == 2
assert read(out / "gc-export-reference.json")["old_unreferenced_input_retained"]
assert read(out / "failed-restore-retained.json")["incomplete_marker_retained"]

installed = read(out / "dependencies-installed.json")
assert installed["source_sha256"] == expected_sources
assert installed["source_and_wheel_bytes_equal"] and installed["isolated"]
assert installed["vendor_modules_imported"] == []
assert len(installed["distributions"]) == 34 and len(installed["migrations_sha256"]) == 13
wheel = backend / ".tools/native-completion-r24/fea_backend-0.1.0-py3-none-any.whl"
assert sha(wheel) == installed["wheel_sha256"]
for filename in ("mypy-final.log", "mypy-linux-types.log"):
    assert "Success: no issues found in 283 source files" in (out / filename).read_text()
assert "All checks passed!" in (out / "ruff-final.log").read_text()
assert "Checked 266" in (out / "web-types-check.log").read_text()

changed = [path for path, value in frozen["backend"].items()
           if baseline["backend"].get(path) != value]
preserved_numerical = [path for path in baseline["backend"]
                      if any(part in path for part in ("/solvers/", "/preprocessing/", "/postprocessing/"))]
for path in preserved_numerical:
    assert baseline["backend"][path] == frozen["backend"][path], path
vendor = [path for path in baseline["backend"] if "/pynite_adapter/" in path]
assert len(vendor) == 5
assert len(changed) == 7
changed_frontend = [path for path, value in frozen["frontend"].items()
                    if baseline["frontend"].get(path) != value]
assert len(changed_frontend) == 2

acceptance = dict(
    step="R24", date="2026-11-06", status="PARTIAL", windows_local_status="READY_FOR_REVIEW",
    scope="Windows/local native static lifecycle, indexed packs, mesh and durable CSV/JSON recovery",
    next_step="R30-S1", full_g1=False,
    ordinary=dict(passed=624, seconds=ordinary_runner["elapsed_seconds"],
                  selection="regression-native.json", complete_root=False,
                  vendor_files_excluded_before_import=ordinary["legacy_files_excluded_before_import"]),
    frontend=dict(passed=128, production_build=True, browser="restored-browser.json"),
    postgres=dict(runtime="PostgreSQL 17.11", successful_executions=executions,
                  successful_unique_nodes=len(selected), profiles=profiles),
    source_files=283, contracts=226, web_types=266, migrations=13,
    migration_head="0012_result_exports", installed_distributions=34,
    changed_backend=changed, changed_frontend=changed_frontend,
    preserved_numerical_files=len(preserved_numerical), preserved_vendor_files=vendor,
    preserved_R23_files=len(baseline["predecessor"]), locks_unchanged=True,
    wheel=dict(path=wheel.relative_to(backend).as_posix(), sha256=sha(wheel)),
    numerical_checks=dict(formula="-F*L**3/(3*E*I)", expected_2d_m=-1000*27/(3*200e9*8.33e-6),
                          expected_3d_m=-0.005625, relative_tolerance=1e-11,
                          absolute_tolerance_m=1e-12, result_queries_equal=True,
                          indexed_blocks_equal=True, export_download_checksums_equal=True,
                          assertions="tests/integration/db/test_r24_recovery.py"),
    constraints=dict(native_only=True, vendor_modules_imported=[],
                     numerical_sources_unchanged=True, resource_limits_changed=False,
                     new_dependencies=False, privileged_browser_endpoints=False),
    not_run=["complete ordinary/PG roots for R24", "actual Linux runtime/recovery",
             "real Supabase/user-data cutover", "cloud/S3/off-site restore",
             "numeric RPO/RTO SLA and rotation target", "engineering-scale/indefinite soak",
             "future modal/history/study/cache domains", "full G1 release approval"],
)
(out / "acceptance.json").write_text(json.dumps(acceptance, indent=2) + "\n", encoding="utf-8")
review_docs = [
    "plans/native-completion-2026-11-01/implementation-notes/R24.md",
    "plans/native-completion-2026-11-01/EXECUTION_STATUS.md",
    "plans/native-completion-2026-11-01/development-log.md",
    "backend/docs/lifecycle.md", "backend/implementation-status.md",
    "backend/README.md", "frontend/README.md",
]
(out / "review-docs-sha256.json").write_text(
    json.dumps({name: sha(root / name) for name in review_docs}, indent=2) + "\n", encoding="utf-8"
)
artifacts = {path.relative_to(out).as_posix(): sha(path) for path in sorted(out.rglob("*"))
             if path.is_file() and path.name not in {"artifact-sha256.json", "finalize.log"}}
(out / "artifact-sha256.json").write_text(json.dumps(artifacts, indent=2) + "\n", encoding="utf-8")
print(json.dumps(dict(status="PARTIAL", windows_local_status="READY_FOR_REVIEW",
                      native=624, frontend=128, postgres_executions=executions,
                      postgres_unique_nodes=len(selected), artifacts=len(artifacts),
                      preserved_R23_files=len(baseline["predecessor"]))))
