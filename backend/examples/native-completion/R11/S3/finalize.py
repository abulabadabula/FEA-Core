"""Fail closed on this increment's actual reports; never rewrite predecessor receipts."""

import hashlib
import json
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

backend = Path(__file__).resolve().parents[4]
root = backend.parent
out = Path(__file__).parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


baseline = read(out / "baseline.json")
preserved = {}
for group in ("predecessor", "locks", "migrations"):
    assert all((root / name).is_file() and digest(root / name) == sha
               for name, sha in baseline[group].items()), group
    preserved[group] = len(baseline[group])
assert digest(root / "docs/GUI_PLAN.zh-CN.en.md") == baseline["gui_plan_sha256"]
changes = [name for name, sha in baseline["sources"].items() if digest(root / name) != sha]
assert set(changes) == {
    "backend/src/fea_backend/api/results.py", "backend/src/fea_backend/domain/queries.py",
    "backend/src/fea_backend/sdk/client.py",
    "backend/src/fea_backend/preprocessing/importers/frontend.py",
}
preserved["unchanged_application_sources"] = len(baseline["sources"]) - len(changes)
preserved["gui_plan_unchanged"] = True

ordinary = read(out / "ordinary-native.json")
assert ordinary["exit_code"] == 0 and ordinary["native_policy_gate_passed"]
assert ordinary["frozen_source"] and ordinary["vendor_modules_imported"] == []
assert ordinary["totals"]["passed"] >= 2304 and not ordinary["not_run"]
assert not any(ordinary["totals"][key] for key in ("failed", "error", "skipped"))
assert ordinary["source_sha256"] == {
    p.relative_to(backend).as_posix(): digest(p)
    for p in sorted((backend / "src").rglob("*.py"))
}
duration = sum(float(s.attrib["time"]) for s in ElementTree.parse(out / "ordinary.xml").iter("testsuite"))
installed = read(out / "installed-audit-final.json")
assert installed["status"] == "passed" and installed["source_count"] == 293
assert all(digest(backend / "src" / name) == sha for name, sha in installed["sources"].items())
web = (out / "frontend-final.log").read_text(encoding="utf-8")
counts = {key: int(re.search(r"\b" + key + r"\s+(\d+)", web)[1]) for key in ("tests", "pass", "fail", "skipped")}
assert counts["tests"] == counts["pass"] >= 136 and counts["fail"] == counts["skipped"] == 0
assert "built in" in web and "error TS" not in web
for platform in ("win32", "linux"):
    assert "Success: no issues found in 293 source files" in (out / f"mypy-{platform}.log").read_text()
assert "All checks passed!" in (out / "ruff.log").read_text()
assert "already formatted" in (out / "format.log").read_text()
review = read(out / "react-review.json")
assert review["status"] == "passed"
assert all(digest(root / name) == sha for name, sha in review["source_sha256"].items())

profiles = {}
nodes = set()
for label, filename, expected in (
    ("pg-modal-browser", "browser-run-6.log", 1),
    ("pg-modal-reads", "modal-reads-final.log", 5),
    ("pg-modal-clients", "modal-clients-final.log", 2),
    ("pg-modal-guards", "modal-guards-final.log", 5),
    ("pg-static-regression", "static-regression-final.log", 2),
):
    log = (out / filename).read_text(encoding="utf-8")
    directory = Path(re.search(
        r"generated xml file: (.+?[/\\]run-[0-9a-f]{32})[/\\]pytest\.xml", log
    )[1]).resolve()
    assert directory.parent == (backend / ".pg-test").resolve()
    runner, native = read(directory / "result.json"), read(directory / "native-profile.json")
    assert runner["exit_code"] == 0 and not runner["timed_out"]
    assert runner["stopped_after_tests"] and runner["database_data_cleanup"] == "removed_after_success"
    assert runner["test_totals"] == dict(tests=expected, failures=0, errors=0, skipped=0)
    assert native["frozen_source"] and native["native_policy_gate_passed"]
    assert native["vendor_modules_imported"] == [] and native["totals"]["passed"] == expected
    assert native["source_sha256"] == ordinary["source_sha256"]
    nodes.update(native["selected"])
    target = out / label
    assert not target.exists()
    target.mkdir()
    for name in ("result.json", "native-profile.json", "pytest.xml", "pytest.log"):
        shutil.copy2(directory / name, target / name)
    profiles[label] = dict(tests=expected, runner=runner, native_sha256=digest(target / "native-profile.json"))
browser = read(out / "browser-modal.json")
assert browser["status"] == "passed" and browser["worker_cli"]["exit_code"] == 0
assert all(browser[key] for key in ("removeAndUndo", "undoRedoRoundtrip", "editInvalidatesReview",
                                  "frozenResultsSurviveEdit", "reloadAndServerRestore", "deletedReadClearsResults"))
assert len(nodes) == 15
receipt = dict(step="R11", subphase="R11-S3", status="READY_FOR_REVIEW",
    scope="Selected Windows/local bounded native modal backend and minimum request/result UI",
    verified_at=datetime.now(UTC).isoformat(), platform="win32", minimum_ui_ready=True,
    ordinary=dict(passed=ordinary["totals"]["passed"], duration_seconds=duration,
                  frozen_source=True, vendor_imports=[], deselected=ordinary["deselected"]),
    frontend=dict(**counts, local_build=True), postgres=dict(passed=15, distinct_nodes=15, profiles=profiles),
    actual_browser_run=True, modal_browser=browser, installed_audit_sha256=digest(out / "installed-audit-final.json"),
    application_sources=293, migrations=13, public_json_files=len(list((backend / "contracts").glob("*.json"))),
    web_types=len(re.findall(r"^export type ", (root / "frontend/src/lib/backend/contracts.ts").read_text(), re.M)),
    preservation=preserved, application_changes=changes,
    not_qualified=["R02 cold-start/long-session reliability", "R12 animated/full mass-source interactions",
                   "actual Linux/cloud/clean-machine runtime", "sparse/engineering scale", "full R30/G1"],
    frontend_late_change=review["late_text_clarification"],
    trial_failures_retained=True)
assert not (out / "acceptance.json").exists()
(out / "acceptance.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
print(json.dumps(dict(status=receipt["status"], ordinary=receipt["ordinary"]["passed"], frontend=counts["pass"], postgres=15)))
