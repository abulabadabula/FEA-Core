"""Verify only the selected R12 client scope, preserving all historical receipts."""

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
for group in ("sources", "contracts", "migrations", "locks", "predecessor"):
    assert all(digest(root / p) == sha for p, sha in b[group].items()), group
assert digest(root / "docs/GUI_PLAN.zh-CN.en.md") == b["gui_plan_sha256"]
installed = read(out / "installed-audit-final.json")
assert installed["status"] == "passed" and installed["source_count"] == 293
assert all(digest(backend / "src" / p) == sha for p, sha in installed["sources"].items())
previous = read(backend / "examples/native-completion/R11/S3/ordinary-native.json")
assert previous["frozen_source"] and previous["totals"]["passed"] == 2304
assert previous["source_sha256"] == {p.removeprefix("backend/"): sha for p, sha in b["sources"].items()}
native = read(out / "native.json")
assert native["exit_code"] == 0 and native["native_policy_gate_passed"] and native["frozen_source"]
assert not native["vendor_modules_imported"] and not native["not_run"]
assert not any(native["totals"][key] for key in ("failed", "error", "skipped"))
assert native["source_sha256"] == previous["source_sha256"]
web = (out / "frontend-final.log").read_text(encoding="utf-8")
counts = {key: int(re.search(r"\b" + key + r"\s+(\d+)", web)[1]) for key in ("tests", "pass", "fail", "skipped")}
assert counts["tests"] == counts["pass"] == 147 and counts["fail"] == counts["skipped"] == 0
assert "built in" in web and "error TS" not in web
assert "All checks passed!" in (out / "ruff.log").read_text()
assert "already formatted" in (out / "format.log").read_text()
assert "Checked 289" in (out / "contracts.log").read_text()
review = read(out / "react-review.json")
assert review["status"] == "passed"
assert all(digest(root / p) == sha for p, sha in review["source_sha256"].items())
profiles = {}
for label, logname in (
    ("pg-tip", "browser-tip-final.log"), ("pg-floor", "browser-floor-final.log"),
    ("pg-shell", "browser-shell-final.log"), ("pg-rigid-closed", "browser-wall-closed.log"),
    ("pg-static", "browser-static-final.log"),
):
    log = (out / logname).read_text(encoding="utf-8")
    directory = Path(re.search(r"generated xml file: (.+?[/\\]run-[0-9a-f]{32})[/\\]pytest\.xml", log)[1]).resolve()
    assert directory.parent == (backend / ".pg-test").resolve()
    runner, gate = read(directory / "result.json"), read(directory / "native-profile.json")
    assert runner["exit_code"] == 0 and not runner["timed_out"] and runner["stopped_after_tests"]
    assert runner["database_data_cleanup"] == "removed_after_success"
    assert runner["test_totals"] == dict(tests=1, failures=0, errors=0, skipped=0)
    assert gate["frozen_source"] and gate["native_policy_gate_passed"] and gate["source_sha256"] == native["source_sha256"]
    assert not gate["vendor_modules_imported"]
    target = out / label
    assert not target.exists()
    target.mkdir()
    for name in ("result.json", "native-profile.json", "pytest.xml", "pytest.log"):
        shutil.copy2(directory / name, target / name)
    profiles[label] = dict(runner=runner, nodes=gate["selected"])
for kind in ("tip", "floor", "shell", "wall"):
    browser = read(out / f"browser-modal-{kind}.json")
    assert browser["status"] == "passed" and browser["sdk_exact_probe"]
    if kind == "wall":
        assert browser["unsupported_geometry_closed"]
    else:
        assert all(browser[key] for key in ("playback", "frozen_geometry", "cancelled_read", "panel_close_pauses", "reload_and_job_restore", "deleted_probe_clears_geometry"))
receipt = dict(step="R12", status="PARTIAL", subphase="R12-S1", subphase_status="READY_FOR_REVIEW",
    verified_at=datetime.now(UTC).isoformat(), platform="win32", scope="Source-mesh normalized modal nodal wireframe/playback and reauthorized float64 probes",
    native=dict(passed=native["totals"]["passed"], full_suite_rerun=False, unchanged_backend_full_suite_reference="R11/S3/ordinary-native.json", matched_previous_full_count=2304),
    frontend=dict(**counts, local_build=True), postgres=dict(distinct_nodes=5, independently_green_profiles=profiles),
    backend_sources_unchanged=293, contracts_unchanged=len(b["contracts"]), migrations_unchanged=13,
    predecessor_files_preserved=len(b["predecessor"]), gui_plan_unchanged=True, locks_unchanged=True,
    runtime_wheel=installed["wheel"], runtime_wheel_sha256=installed["wheel_sha256"],
    not_qualified=["generated/compiled rigid-face geometry mapping", "missing XYZ/formulation channels", "full mass-source/contribution/coverage/dependency UI", "R02 reliability", "Linux/cloud/clean-machine/engineering scale/full R30/G1"],
    initial_wall_trial_retained=True,
    late_refinement="Tip/floor healthy flows preceded only an explicit unmapped-compiled-node refusal code/message; final shell/rigid/static profiles and all frontend tests use the refined build.")
assert not (out / "acceptance.json").exists()
(out / "acceptance.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
print(json.dumps(dict(status=receipt["status"], selected=receipt["subphase_status"], native=native["totals"]["passed"], frontend=147, postgres=5)))
