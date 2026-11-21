"""Audit actual final runs and immutable predecessors before recording R21 readiness."""
import hashlib
import json
import re
import shutil
import zipfile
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
baseline = read(out / "baseline.json")
frozen = read(out / "frozen-inputs.json")
assert {"backend/" + k: v for k, v in current.items()} == frozen["backend"]
assert {"frontend/src/" + k: v for k, v in frontend.items()} == frozen["frontend"]
assert {"backend/" + k: v for k, v in contracts.items()} == frozen["contracts"]
for name, value in baseline["locks"].items():
    assert sha(root / name) == value, name
for name, value in baseline["predecessor_evidence"].items():
    assert sha(root / name) == value, name
prior = read(backend / "examples/native-completion/R10/acceptance.json")
for group in ("vendor_interface_sha256", "historical_R09_artifact_sha256"):
    for name, value in prior[group].items():
        assert sha(root / name) == value, name
for name, value in baseline["source"].items():
    if any(part in name for part in ("/solvers/", "/preprocessing/", "/postprocessing/")):
        assert sha(root / name) == value, name

native = read(out / "regression-native.json")
assert native["exit_code"] == 0 and native["native_policy_gate_passed"]
assert native["frozen_source"] and native["vendor_modules_imported"] == []
assert native["source_sha256"] == current == native["source_sha256_at_end"]
assert len(native["selected"]) == 599 and set(native["outcomes"].values()) == {"passed"}
assert read(out / "regression-runner.json")["exit_code"] == 0
assert "599 passed" in (out / "regression.log").read_text(encoding="utf-8")
assert "pass 124" in (out / "frontend-final.log").read_text(encoding="utf-8-sig")
for target in ("win32", "linux"):
    assert "Success: no issues found in 281 source files" in (
        out / ("mypy-final-" + target + ".log")).read_text(encoding="utf-8-sig")
assert "All checks passed!" in (out / "ruff-final.log").read_text(encoding="utf-8-sig")
assert "491 files already formatted" in (out / "format-final.log").read_text(encoding="utf-8-sig")
assert "264 actual web contract types" in (out / "contracts-final.log").read_text(encoding="utf-8-sig")
assert "built in" in (out / "build-final.log").read_text(encoding="utf-8-sig")

profiles = {}
for label, log, expected in (
    ("mixed_beam_shell", "pg-mixed-fourth.log", 1),
    ("export_failures_races_migrations", "pg-final-failures.log", 5),
    ("queue_artifacts_lifecycle", "pg-final-queue.log", 52),
    ("http_and_legacy_restore", "pg-final-http-restore.log", 19),
    ("installed_worker_browser", "pg-browser-fourth.log", 1),
):
    text = (out / log).read_text(encoding="utf-8-sig")
    run = re.findall(r"run-[a-f0-9]{32}", text)[-1]
    folder = backend / ".pg-test" / run
    result, manifest = read(folder / "result.json"), read(folder / "native-profile.json")
    assert result["exit_code"] == 0 and not result["timed_out"] and result["stopped_after_tests"]
    assert result["test_totals"] == dict(tests=expected, failures=0, errors=0, skipped=0)
    assert manifest["exit_code"] == 0 and manifest["frozen_source"]
    assert manifest["vendor_modules_imported"] == []
    assert manifest["source_sha256"] == current == manifest["source_sha256_at_end"]
    destination = out / "profiles" / label
    destination.mkdir(parents=True, exist_ok=True)
    for name in ("result.json", "native-profile.json", "pytest.xml", "pytest.log"):
        shutil.copy2(folder / name, destination / name)
    profiles[label] = dict(run=run, tests=expected, runtime=result["runtime"],
                           selected=result["selected_test_paths"], test_timeout_seconds=300,
                           receipt=(destination / "result.json").relative_to(backend).as_posix())

browser = read(out / "browser-round4.json")
assert browser["status"] == "passed" and browser["external"] == browser["pageErrors"] == []
assert browser["frontend_source_sha256"] == frontend
assert browser["frontend_build_sha256"] == build
assert [e["rows"] for e in browser["exports"]] == [704, 11]
assert all(e["exact_component_error"] == 0 for e in browser["exports"])
assert len(browser["worker_cli"]) == 2
for worker in browser["worker_cli"]:
    logs = [p for p in (out / "worker-cli").glob("*.stdout")
            if read(p).get("job_id") == worker["job_id"]]
    assert len(logs) == 1
    command = read(logs[0].with_suffix(".json"))
    assert Path(command["command"][0]).resolve() == (backend / ".venv-native/Scripts/python.exe").resolve()
    assert command["exit_code"] == 0 and not command["timed_out"]
    assert command["wall_limit_seconds"] == 45 and command["elapsed_seconds"] < 45
visual = read(out / "visual-review.json")
assert visual["sha256"] == sha(out / "browser-round4.png") and visual["reviewed"]

mixed = read(out / "mixed-exchange-ade2564c-385e-4f62-9036-7989fe22847f.json")
assert [(v["field"], v["format"], v["query_rows"]) for v in mixed] == [
    ("member_force", "csv", 704), ("member_force", "json", 704),
    ("shell_surface_stress", "csv", 576), ("shell_surface_stress", "json", 576)]
for value in mixed:
    assert value["maximum_component_error"] == 0 and value["minimum_pages"] >= 3
    reference = value["output"]["artifact"]
    candidates = list(out.glob(value["field"] + "-*." + value["format"]))
    assert any("sha256:" + sha(p) == reference["checksum"] for p in candidates)

installed = read(out / "dependencies-installed.json")
assert installed["source_sha256"] == current and installed["vendor_modules_imported"] == []
assert len(installed["migrations_sha256"]) == 13
generic = read(out / "installed-generic.log")
assert generic["installed_sources_equal"] == 281 and generic["http_paths"] == 48
assert generic["packaged_migration_head"] == "0012_result_exports"
assert generic["vendor_modules_imported"] == [] and generic["isolated_native_child"]
formatted = read(out / "installed-export-second.log")
assert formatted["status"] == "passed" and formatted["source_bytes_equal"]
assert formatted["vendor_modules_imported"] == []
assert [r["rows"] for r in formatted["exports"]] == [704, 704]
wheel = backend / ".tools/native-completion-r21/fea_backend-0.1.0-py3-none-any.whl"
with zipfile.ZipFile(wheel) as archive:
    for name in current:
        assert archive.read(name.removeprefix("src/")) == (backend / name).read_bytes()
    for name in installed["migrations_sha256"]:
        assert archive.read("fea_backend/_migrations/" + name) == (backend / "migrations" / name).read_bytes()

# Only the final browser fixture/driver changed after the earlier whole-input snapshot.
final_inputs = dict(backend={"backend/" + k: v for k, v in current.items()},
                    frontend={"frontend/src/" + k: v for k, v in frontend.items()},
                    contracts={"backend/" + k: v for k, v in contracts.items()},
                    drivers=hashes(backend / "tests", root, "*.py"),
                    scripts=hashes(backend / "scripts", root),
                    migrations=installed["migrations_sha256"], build=build)
allowed = {"drivers": "backend/tests/integration/db/test_r21_browser.py",
           "scripts": "backend/scripts/browser_exports_acceptance.mjs"}
for group in ("drivers", "scripts"):
    changes = [k for k, v in frozen[group].items() if final_inputs[group].get(k) != v]
    assert changes == [allowed[group]], (group, changes)
for file, key in (("browser-scope-first.py.txt", allowed["drivers"]),
                  ("browser-scope-first.mjs.txt", allowed["scripts"])):
    assert sha(out / "drivers" / file) == frozen["drivers" if file.endswith("py.txt") else "scripts"][key]
(out / "verification-inputs-final.json").write_text(json.dumps(final_inputs, indent=2) + "\n", encoding="utf-8")

value = dict(step="R21", date=datetime.now(UTC).isoformat(), status="READY_FOR_REVIEW",
    scope="Windows static CSV and fea-static-exchange/1 JSON on the existing queue",
    native_tests=599, frontend_tests=124, postgres_tests=sum(p["tests"] for p in profiles.values()),
    profiles=profiles, backend_sources=len(current), frontend_sources=len(frontend),
    raw_contracts=len(contracts), web_types=264, http_paths=48,
    migration_head="0012_result_exports", maximum_component_error=0,
    mixed_exchange=mixed, browser=browser["exports"],
    source_sha256=current, source_freeze=True, vendor_modules_imported=[],
    retained_R10_files=len(baseline["predecessor_evidence"]),
    retained_R09_files=len(prior["historical_R09_artifact_sha256"]), retained_vendor_interfaces=5,
    numerical_kernels_and_tolerances_changed=False,
    wheel=dict(path=wheel.relative_to(backend).as_posix(), sha256=sha(wheel)),
    limits=dict(wall_seconds=30, formatter_memory_mib=256, matching_rows=100000,
                scanned_rows=500000, pages=5001, metadata_bytes=1048576,
                spool_bytes=16777216, export_bytes=16777216,
                worker_cli_seconds=45, browser_seconds=180, pg_seconds=300, native_regression_seconds=600),
    not_run=["actual Linux runtime", "target cloud", "full numerical/repository roots",
             "long-session/concurrency release", "engineering-scale throughput",
             "dynamic/nonlinear reports", "HTML/PDF reports (not selected)"],
    R02_status="PARTIAL", next_step="R22 Windows", commit_push_deploy=False)
(out / "acceptance.json").write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
manifest = {p.relative_to(root).as_posix(): sha(p) for p in sorted(out.rglob("*"))
            if p.is_file() and p.name not in {"artifact-sha256.json", "hash-audit.log"}}
manifest.update({p.relative_to(root).as_posix(): sha(p) for p in (
    root / "plans/native-completion-2026-11-01/implementation-notes/R21.md",
    root / "plans/native-completion-2026-11-01/EXECUTION_STATUS.md",
    root / "plans/native-completion-2026-11-01/development-log.md",
    backend / "docs/static-exports.md", backend / "docs/api.md", backend / "README.md",
    backend / "implementation-status.md", root / "frontend/README.md", wheel)})
(out / "artifact-sha256.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
print(json.dumps(dict(status=value["status"], native_tests=599, frontend_tests=124,
                     postgres_tests=value["postgres_tests"], artifact_hashes=len(manifest))))
