"""Verify this increment and copy only its bounded test receipts."""

import hashlib
import json
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path

out = Path(__file__).resolve().parent
backend = out.parents[3]
root = backend.parent


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


b = read(out / "baseline.json")
for group in ("predecessor", "locks", "migrations"):
    assert all(digest(root / p) == sha for p, sha in b[group].items()), group
assert digest(root / "docs/GUI_PLAN.zh-CN.en.md") == b["gui_plan_sha256"]
assert all(digest(root / p) == sha for p, sha in b["sources"].items()
           if "/solvers/" in p)
installed = read(out / "installed-audit-final.json")
assert installed["status"] == "passed" and installed["source_count"] == 295
assert read(out / "installed-migrations.json")["count"] == 13
current_sources = {"src/" + p: digest(backend / "src" / p) for p in installed["sources"]}
assert current_sources == {"src/" + p: sha for p, sha in installed["sources"].items()}
native = read(out / "ordinary-final-native.json")
assert native["exit_code"] == 0 and native["native_policy_gate_passed"] and native["frozen_source"]
assert not native["vendor_modules_imported"]
assert not any(native["totals"][key] for key in ("failed", "error", "skipped"))
assert native["source_sha256"] == current_sources
assert native["totals"]["passed"] >= 2315
assert read(out / "ordinary-final-command.json")["exit_code"] == 0
web = (out / "frontend-final.log").read_text(encoding="utf-8")
counts = {key: int(re.search(r"\b" + key + r"\s+(\d+)", web)[1])
          for key in ("tests", "pass", "fail", "skipped")}
assert counts["tests"] == counts["pass"] == 152 and counts["fail"] == counts["skipped"] == 0
assert "built in" in web and "error TS" not in web
assert "All checks passed!" in (out / "ruff.log").read_text()
assert "already formatted" in (out / "format.log").read_text()
assert "Checked 293" in (out / "contracts.log").read_text()
types = read(out / "type-checks.json")
assert types["win32"]["exit_code"] == types["linux"]["exit_code"] == 0
assert "no issues found in 295 source files" in (out / "mypy-linux.log").read_text()
review = read(out / "react-review.json")
assert review["status"] == "passed"
assert all(digest(root / p) == sha for p, sha in review["source_sha256"].items())
profiles = {}
for label, logname, count in (
    ("pg-geometry", "pg-geometry-final.log", 4),
    ("pg-wall-browser", "browser-wall-final.log", 1),
    ("pg-mesh-browser", "browser-mesh-final.log", 1),
    ("pg-recovery", "pg-recovery-final.log", 1),
    ("pg-static-browser", "browser-static-final.log", 1),
):
    log = (out / logname).read_text(encoding="utf-8")
    directory = Path(re.search(r"generated xml file: (.+?[/\\]run-[0-9a-f]{32})[/\\]pytest\.xml", log)[1]).resolve()
    assert directory.parent == (backend / ".pg-test").resolve()
    runner, gate = read(directory / "result.json"), read(directory / "native-profile.json")
    assert runner["exit_code"] == 0 and not runner["timed_out"] and runner["stopped_after_tests"]
    assert runner["database_data_cleanup"] == "removed_after_success"
    assert runner["test_totals"] == dict(tests=count, failures=0, errors=0, skipped=0)
    assert gate["frozen_source"] and gate["native_policy_gate_passed"]
    assert gate["source_sha256"] == current_sources and not gate["vendor_modules_imported"]
    target = out / label
    assert not target.exists()
    target.mkdir()
    for name in ("result.json", "native-profile.json", "pytest.xml", "pytest.log"):
        shutil.copy2(directory / name, target / name)
    profiles[label] = dict(runner=runner, nodes=gate["selected"])
for kind in ("wall", "mesh"):
    browser = read(out / f"browser-modal-{kind}.json")
    assert browser["status"] == "passed"
    assert all(browser[key] for key in ("compiled_mapping", "sdk_exact_probe", "playback",
               "frozen_geometry", "cancelled_read", "panel_close_pauses",
               "reload_and_job_restore", "deleted_probe_clears_geometry"))
    assert not browser["pageErrors"] and not browser["external"]
contracts = sorted((backend / "contracts").glob("*.json"))
assert len(contracts) == 246
receipt = dict(
    step="R12", status="PARTIAL", subphase="R12-S2", subphase_status="READY_FOR_REVIEW",
    verified_at=datetime.now(UTC).isoformat(), platform="win32",
    scope="Authoritative frozen compiled/generated modal geometry, rigid links, lineage and guarded viewer",
    native=dict(passed=native["totals"]["passed"], full_ordinary_suite=True,
                frozen_source=True, vendor_modules_imported=[]),
    frontend=dict(**counts, local_build=True),
    postgres=dict(distinct_nodes=sum(len(p["nodes"]) for p in profiles.values()),
                  independently_green_profiles=profiles),
    installed_source_count=295, public_json_count=246, web_type_count=293,
    runtime_wheel=installed["wheel"], runtime_wheel_sha256=installed["wheel_sha256"],
    predecessor_files_preserved=len(b["predecessor"]), migrations_unchanged=13,
    locks_unchanged=True, gui_plan_unchanged=True, solvers_unchanged=True,
    retained_failed_trials=["pg-geometry-trial1.log", "ordinary.log"],
    initial_full_trial=read(out / "ordinary-native.json")["totals"],
    not_qualified=["full mass-source/contribution/coverage/dependency UI",
                   "missing XYZ/formulation channels", "R02 timing reliability",
                   "Linux/cloud/clean-machine/engineering scale/full R30/G1"],
)
assert not (out / "acceptance.json").exists()
(out / "acceptance.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
(out / "source-checksums.json").write_text(json.dumps({
    p.relative_to(root).as_posix(): digest(p)
    for folder, pattern in (("backend/src", "*.py"), ("backend/tests", "*.py"),
                            ("backend/scripts", "*.py"), ("backend/scripts", "*.mjs"),
                            ("frontend/src", "*"), ("frontend/tests", "*.mjs"),
                            ("backend/contracts", "*.json"))
    for p in sorted((root / folder).rglob(pattern)) if p.is_file()
}, indent=2) + "\n", encoding="utf-8")
(out / "artifact-map.json").write_text(json.dumps({
    p.relative_to(root).as_posix(): digest(p)
    for p in sorted(out.rglob("*")) if p.is_file() and p.name != "artifact-map.json"
}, indent=2) + "\n", encoding="utf-8")
print(json.dumps(dict(status=receipt["status"], selected=receipt["subphase_status"],
                     native=native["totals"]["passed"], frontend=152,
                     postgres=receipt["postgres"]["distinct_nodes"])))
