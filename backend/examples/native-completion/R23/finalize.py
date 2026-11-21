"""Verify complete native selection and independent PG receipts before R23 handoff."""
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
    return {p.relative_to(relative).as_posix(): sha(p) for p in sorted(folder.rglob(pattern))
            if p.is_file() and "__pycache__" not in p.parts}

def without_cache(items):
    return {k:v for k,v in items.items() if "__pycache__" not in k}

current = hashes(backend / "src", backend, "*.py")
frontend = hashes(root / "frontend/src", root / "frontend/src")
build = hashes(root / "frontend/dist", root / "frontend/dist")
baseline, frozen = read(out / "baseline.json"), read(out / "frozen-inputs.json")
assert baseline["backend"] == frozen["backend"] == {"backend/"+k:v for k,v in current.items()}
assert baseline["frontend"] == frozen["frontend"] == {"frontend/src/"+k:v for k,v in frontend.items()}
assert baseline["contracts"] == frozen["contracts"] == hashes(backend / "contracts", root, "*.json")
assert baseline["migrations"] == frozen["migrations"] == hashes(backend / "migrations", root, "*.py")
assert frozen["build"] == {"frontend/dist/"+k:v for k,v in build.items()}
for group in ("locks", "predecessor"):
    for name, value in baseline[group].items():
        assert sha(root / name) == value, name
previous = read(backend / "examples/native-completion/R22/baseline.json")
for name, value in previous["predecessor"].items():
    assert sha(root / name) == value, name

# Only the DB-only Worker test and its browser driver were corrected after the
# ordinary run. Preserve original bytes and do not replace its original JUnit.
inputs = dict(drivers=hashes(backend / "tests", root, "*.py"),
              scripts=hashes(backend / "scripts", root))
allowed = {"drivers":"backend/tests/integration/db/test_workers.py",
           "scripts":"backend/scripts/browser_acceptance.mjs"}
for group in ("drivers", "scripts"):
    before = without_cache(frozen[group])
    changed = [k for k in set(before)|set(inputs[group]) if before.get(k) != inputs[group].get(k)]
    assert changed == [allowed[group]], (group, changed)
for file, group in (("test_workers-first.py.txt","drivers"),
                    ("browser_acceptance-first.mjs.txt","scripts")):
    assert sha(out/"drivers"/file) == frozen[group][allowed[group]]
inputs.update(backend={"backend/"+k:v for k,v in current.items()},
              frontend={"frontend/src/"+k:v for k,v in frontend.items()},build=build)
(out/"verification-inputs-final.json").write_text(json.dumps(inputs,indent=2)+"\n",encoding="utf-8")

native = read(out / "ordinary-first-native.json")
assert native["exit_code"] == 0 and native["native_policy_gate_passed"] and native["frozen_source"]
assert native["source_sha256"] == current == native["source_sha256_at_end"]
assert native["vendor_modules_imported"] == [] and native["not_run"] == []
assert len(native["selected"]) == len(native["outcomes"]) == 2206
assert native["totals"] == dict(passed=2206,failed=0,error=0,skipped=0)
assert len(native["deselected"]) == 5 and len(native["legacy_files_excluded_before_import"]) == 7
assert read(out/"ordinary-first-runner.json")["exit_code"] == 0
assert "pass 128" in (out/"frontend-final.log").read_text(encoding="utf-8-sig")
for target in ("win32","linux"):
    assert "Success: no issues found in 282 source files" in (out/f"mypy-final-{target}.log").read_text(encoding="utf-8-sig")
for file, expected in (("ruff-final.log","All checks passed!"),
                       ("format-final.log","498 files already formatted"),
                       ("contracts-final.log","265 actual web contract types"),
                       ("build-final.log","built in")):
    assert expected in (out/file).read_text(encoding="utf-8-sig"), file

profiles = {}
for label, log, expected in (
    ("parallel_surfaces", "concurrent-first-test_surface_behaviors_production.log", 6),
    ("parallel_mitc4", "concurrent-first-test_mitc4_production.log", 6),
    ("parallel_spatial", "concurrent-first-test_native3d_production.log", 5),
    ("four_project_scope", "pg-scopes-second.log", 1),
    ("combined_long_session", "pg-long-second.log", 47),
    ("access_and_queue", "pg-access-queue-first.log", None),
    ("indexed_and_export_faults", "pg-indexed-exports-first.log", 14),
    ("installed_export_browser", "pg-export-browser-first.log", 1),
):
    content = (out/log).read_text(encoding="utf-8-sig")
    run = re.findall(r"run-[a-f0-9]{32}",content)[-1]
    folder = backend/".pg-test"/run
    result, manifest = read(folder/"result.json"),read(folder/"native-profile.json")
    count = result["test_totals"]["tests"]
    assert count > 0 and (expected is None or count == expected)
    assert result["test_totals"] == dict(tests=count,failures=0,errors=0,skipped=0)
    assert result["exit_code"] == 0 and not result["timed_out"] and result["stopped_after_tests"]
    assert result["database_data_cleanup"] == "removed_after_success"
    assert manifest["exit_code"] == 0 and manifest["frozen_source"] and manifest["native_policy_gate_passed"]
    assert manifest["source_sha256"] == current == manifest["source_sha256_at_end"]
    assert manifest["vendor_modules_imported"] == [] and not manifest["not_run"]
    assert len(manifest["selected"]) == count and set(manifest["outcomes"].values()) == {"passed"}
    if not label.startswith("parallel_"):
        assert result["periodic_traceback_mode"] == "python-gil-frames"
    destination = out/"profiles"/label
    destination.mkdir(parents=True,exist_ok=True)
    for name in ("result.json","native-profile.json","pytest.xml","pytest.log"):
        shutil.copy2(folder/name,destination/name)
    profiles[label] = dict(run=run,tests=count,selected=manifest["selected"],
        timeout_seconds=result["test_timeout_seconds"], runtime=result["runtime"],
        diagnostic_mode=result.get("periodic_traceback_mode","original native C watchdog (no dump triggered)"))
first = read(backend/".pg-test/run-fdf04328b5a84a8bbf994e0ace5d8a29/native-profile.json")
assert first["totals"] == dict(passed=42,failed=5,error=0,skipped=0)
assert first["selected"] == profiles["combined_long_session"]["selected"]
assert read(backend/".pg-test/run-fdf04328b5a84a8bbf994e0ace5d8a29/result.json")["stopped_after_tests"]

probe = read(out/"schema-diagnostic-ab.json")
assert [p["exit_code"] for p in probe] == [3221225477,0]
cpu = read(out/"cpu-stress.json")
assert cpu["status"] == "passed" and len(cpu["observations"]) == 20 and cpu["concurrency"] == 4
assert all(v["passed"] and v["grandchild_dead"] and v["root_dead"] for v in cpu["observations"])
assert all(v["limits"]["cpu_seconds"] == 0.4 for v in cpu["observations"])
benchmark = read(out/"benchmark.json")
assert benchmark["source_sha256"] == current and benchmark["script_sha256"] == sha(backend/"scripts/benchmark_runtime.py")
observations = benchmark["observations"]
assert len(observations) == 6 and benchmark["concurrency"] == 2 and benchmark["blas_threads_per_child"] == 1
assert max(v["absolute_error"] for v in observations) <= 1e-12
assert any(max(a["started_ms"],b["started_ms"]) < min(a["finished_ms"],b["finished_ms"])
           for i,a in enumerate(observations) for b in observations[i+1:])
scope = read(out/"scope-matrix.json")
assert scope["status"] == "passed" and scope["projects"] == 4 and scope["tenants"] == 2
assert scope["remaining_reserved_ms"] == 0 and scope["warmed_indexed_reads_reauthorized"]
installed = read(out/"dependencies-installed.json")
assert installed["source_sha256"] == current and installed["source_and_wheel_bytes_equal"]
assert installed["vendor_modules_imported"] == [] and installed["isolated"]
generic = read(out/"installed-generic.log")
assert generic["installed_sources_equal"] == 282 and generic["vendor_modules_imported"] == []
assert generic["http_paths"] == 48 and generic["isolated_native_child"]
browser = read(out/"r21-replay/browser-round23.json")
assert browser["status"] == "passed" and browser["external"] == browser["pageErrors"] == []
assert browser["frontend_source_sha256"] == frontend and browser["frontend_build_sha256"] == build
assert [e["rows"] for e in browser["exports"]] == [704,11]
for dimension in (2,3):
    receipt = read(out/f"browser-{dimension}d-final.json")
    assert receipt["dimension"] == dimension and receipt["pageErrors"] == [] and receipt["external"] == []
    assert receipt["editedModelRetainedFrozenResult"] and receipt["repeatedSaveRetainedFrozenResult"]
    assert receipt["refreshRequiredReauthentication"] and not receipt["storageContainsCredential"]
visual = read(out/"visual-review.json")
assert visual["reviewed"]
for name,value in visual["screenshots"].items():
    assert sha(out/name) == value
assert read(out/"release-component.json")["g1_release_allowed"] is False

value = dict(step="R23",date=datetime.now(UTC).isoformat(),status="PARTIAL",
    Windows_status="READY_FOR_REVIEW",scope="current native Windows ordinary profile and declared critical PG/browser/concurrency workloads",
    native_tests=2206,frontend_tests=128,postgres_test_executions=sum(p["tests"] for p in profiles.values()),
    postgres_profiles=profiles,full_long_session_cases=47,failed_prior_long_session=dict(passed=42,failed=5),
    backend_sources=282,frontend_sources=215,raw_contracts=225,web_types=265,http_paths=48,
    migration_head="0012_result_exports",application_and_frontend_source_unchanged=True,
    source_sha256=current,vendor_modules_imported=[],vendor_cases_deselected=5,vendor_files_excluded_before_import=7,
    diagnostic_probe=probe,cpu_probes=20,cpu_concurrency=4,cpu_limit_seconds=0.4,
    historical_cpu_missing_pid="not reproduced; original assertion retained, no universal root-cause claim",
    benchmark=dict(samples=6,concurrency=2,p95_ms=benchmark["p95_ms"],
                   maximum_absolute_error=max(v["absolute_error"] for v in observations),sla=None),
    installed_wheel_reused=".tools/native-completion-r22/fea_backend-0.1.0-py3-none-any.whl",
    installed_wheel_sha256=installed["wheel_sha256"],retained_R22_evidence_files=len(baseline["predecessor"]),
    retained_R21_evidence_files=len(previous["predecessor"]),locks_unchanged=True,
    numerical_or_individual_case_limits_changed=False,g1_release_allowed=False,
    not_run=["actual Linux runtime/reliability", "remote CI", "clean VM", "target cloud/TLS/S3/OIDC",
             "all PG modules in one suite", "engineering-scale or production-load SLA", "indefinite soak"],
    R02_status="PARTIAL",R22_status="PARTIAL",next_step="R24 local",commit_push_deploy=False)
(out/"acceptance.json").write_text(json.dumps(value,indent=2)+"\n",encoding="utf-8")
manifest = {p.relative_to(root).as_posix():sha(p) for p in sorted(out.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts and p.name not in
            {"artifact-sha256.json","hash-audit.log","finalize.log"}}
for path in (root/"plans/native-completion-2026-11-01/implementation-notes/R23.md",
             root/"plans/native-completion-2026-11-01/EXECUTION_STATUS.md",
             root/"plans/native-completion-2026-11-01/development-log.md",
             backend/"implementation-status.md",backend/"docs/release/README.md",backend/"docs/release/matrix.md"):
    manifest[path.relative_to(root).as_posix()] = sha(path)
(out/"artifact-sha256.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
print(json.dumps(dict(status=value["status"],Windows_status=value["Windows_status"],native_tests=2206,
    postgres_test_executions=value["postgres_test_executions"],profiles=len(profiles),artifact_hashes=len(manifest))))
