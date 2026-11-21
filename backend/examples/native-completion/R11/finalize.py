"""Verify retained evidence and emit the bounded R11-S1 handoff once."""

import hashlib
import json
import platform
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

backend = Path(__file__).resolve().parents[3]
root = backend.parent
out = Path(__file__).parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hashes(folder, pattern="*"):
    return {
        p.relative_to(root).as_posix(): sha(p)
        for p in sorted(folder.rglob(pattern))
        if p.is_file() and "__pycache__" not in p.parts
    }


assert not (out / "acceptance.json").exists(), "Retain prior final receipts"
baseline = json.loads((out / "baseline.json").read_bytes())
current = hashes(backend / "src", "*.py")
changed = [name for name, value in baseline["backend"].items() if current.get(name) != value]
added = sorted(current.keys() - baseline["backend"].keys())
assert changed == ["backend/src/fea_backend/solvers/native/advanced3d/api.py"], changed
assert added == [
    "backend/src/fea_backend/domain/modal.py",
    "backend/src/fea_backend/postprocessing/modal.py",
    "backend/src/fea_backend/postprocessing/modal_inputs.py",
    "backend/src/fea_backend/postprocessing/modal_reference.py",
], added
for section, folder, pattern in (
    ("frontend", root / "frontend/src", "*"),
    ("contracts", backend / "contracts", "*.json"),
    ("migrations", backend / "migrations", "*.py"),
):
    assert hashes(folder, pattern) == baseline[section], section
for name, expected in baseline["locks"].items():
    assert sha(root / name) == expected, name
for name, expected in baseline["predecessor"].items():
    assert sha(root / name) == expected, name
assert sha(root / "docs/GUI_PLAN.zh-CN.en.md") == baseline["user_gui_plan"]
for name, expected in baseline["tests"].items():
    assert sha(root / name) == expected, name
new_tests = sorted(hashes(backend / "tests", "*.py").keys() - baseline["tests"].keys())
assert new_tests == ["backend/tests/numerical/native3d/test_modal_quality.py"]
native = json.loads((out / "affected-native.json").read_bytes())
assert native["exit_code"] == 0 and native["native_policy_gate_passed"]
assert native["frozen_source"] and not native["not_run"] and not native["collection_errors"]
assert not native["vendor_modules_imported"]
assert native["source_sha256"] == native["source_sha256_at_end"]
assert {"backend/" + k: v for k, v in native["source_sha256"].items()} == current
cases = ET.parse(out / "affected.xml").getroot().findall(".//testcase")
assert len(cases) == len(native["selected"]) == 759
assert len(native["outcomes"]) == 759 and set(native["outcomes"].values()) == {"passed"}
assert not any(case.find(tag) is not None for case in cases for tag in ("failure", "error", "skipped"))
modal_cases = [case for case in cases if "test_modal_quality" in case.get("classname", "")]
assert len(modal_cases) == 51
for name in ("mypy-win32", "mypy-linux"):
    assert "Success: no issues found in 287 source files" in (out / f"{name}.log").read_text()
assert "All checks passed!" in (out / "ruff.log").read_text()
assert "475 files already formatted" in (out / "format.log").read_text()
installed = json.loads((out / "installed/receipt.json").read_bytes())
assert installed["status"] == "passed" and installed["source_count"] == 287
assert len(installed["distributions"]) == 34 and not installed["vendor_modules_imported"]
wheel = root / ".tools/native-completion-r11/fea_backend-0.1.0-py3-none-any.whl"
assert sha(wheel) == installed["wheel_sha256"]
assert {"backend/src/" + k: v for k, v in installed["sources"].items()} == current
(out / "final-source.json").write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")
receipt = dict(
    step="R11", status="PARTIAL", subphase="R11-S1", subphase_status="READY_FOR_REVIEW",
    scope="Frozen modal input, independent numerical quality, existing local API/CLI enforcement",
    production_modal_enabled=False, verified_at=datetime.now(UTC).isoformat(),
    platform=sys.platform, python=platform.python_version(),
    regression=dict(passed=759, new_modal_checks=51, duration_seconds=179.99,
                    deselected=native["deselected"], excluded_files=native["legacy_files_excluded_before_import"],
                    native_policy_gate_passed=True, vendor_modules_imported=[], frozen_source=True,
                    junit_sha256=sha(out / "affected.xml"), native_manifest_sha256=sha(out / "affected-native.json")),
    retained_rounds=[
        dict(report="quality-round1.xml", passed=44, failed=1, reason="Fixture requested 6 finite modes for rank-5 rigid line; corrected request without altering physics"),
        dict(report="quality-round2.xml", passed=50, failed=0, scope="Before existing local API integration test"),
    ],
    checks=dict(mypy_win32_sources=287, mypy_linux_target_sources=287, actual_linux_run=False,
                ruff="passed", formatted_files=475),
    package=dict(path=wheel.relative_to(root).as_posix(), sha256=sha(wheel), sources=287,
                 distributions=34, receipt="installed/receipt.json",
                 maximum_frequency_error_hz=max(v["absolute_error_hz"] for v in installed["observations"])),
    changes=dict(existing_application_files=changed, new_application_files=added, new_tests=new_tests),
    preservation=dict(predecessor_files=len(baseline["predecessor"]),
                      existing_application_files_unchanged=len(baseline["backend"]) - len(changed),
                      frontend_files=len(baseline["frontend"]), public_contract_files=len(baseline["contracts"]),
                      migrations=len(baseline["migrations"]), locks=True, vendor_interfaces=True, user_gui_plan=True),
    not_run=["complete ordinary suite", "real PostgreSQL modal plan/Worker/publication/query", "production cancellation/resource/revocation/tamper", "SDK/modal UI/browser", "frontend build/tests (unchanged)", "modal backup/export/lifecycle integration", "actual Linux", "cloud/deployment/engineering scale/long session"],
    next_step="R11-S2 existing production plan/adapter/isolated Worker/fenced publication and distinct modal queries/SDK/minimum UI",
)
(out / "acceptance.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
with (root / "plans/native-completion-2026-11-01/development-log.md").open("a", encoding="utf-8") as f:
    f.write(
        "\n## 2026-11-06 — R11-S1 verification and partial handoff\n\n"
        "Implemented explicit frozen compiled modal input/raw/quality contracts and a separate "
        "postprocessor rebuilding K/M/T. Independent spectral K whitening and mass-range "
        "projection check lowest finite modes, complete repeated groups and accessible mass; "
        "raw shapes/scalars cannot self-certify. Connected the gate to the existing local API/CLI "
        "before return or local spectrum consumption. Only preexisting application change is "
        "advanced3d/api.py; four new source modules, one new numerical test file. Kernel mathematics, "
        "static contracts, frontend, migrations and locks remain unchanged.\n\n"
        "Retained first 44-pass/one-failure round: a straight zero-radius rigid-line fixture "
        "requested six finite modes for rank five. Corrected only the request, preserving rejection "
        "and massless physics; expanded standalone round passed50. Final frozen-source affected "
        "run passed759 (51 new modal checks), one vendor case deselected, seven vendor files "
        "excluded before import, no missing outcomes/vendor imports,179.99s. Strict win32/Linux "
        "type targets pass287 sources; Ruff and475-file formatting pass. Rebuilt/reinstalled "
        "noneditable native+SDK wheel in the existing environment:287 repository/wheel/installed "
        "source matches,34 distributions, actual installed isolated API/CLI and analytical tip "
        "frequencies pass (max8.881784197001252e-16Hz). All2286 predecessor receipts and user GUI "
        "bytes are preserved. Full regression/PG/browser claims from R30 are historical, not "
        "inherited for this changed application source.\n\n"
        "R11 remains PARTIAL; selected S1 component/local enforcement READY_FOR_REVIEW only. "
        "No production modal registration, PG/isolated Worker/publication/query, SDK/UI or real "
        "fault/browser/lifecycle acceptance yet. Next R11-S2 connects the existing production "
        "pipeline and verifies those paths; no later physics/step, vendor execution, deployment, "
        "commit/push or sub-agent. Current capability docs/status/notes identify every gap.\n"
    )
docs = [
    root / "plans/native-completion-2026-11-01/development-log.md",
    root / "plans/native-completion-2026-11-01/EXECUTION_STATUS.md",
    root / "plans/native-completion-2026-11-01/implementation-notes/R11.md",
    backend / "README.md", backend / "implementation-status.md",
    backend / "docs/native-advanced-3d.md", backend / "docs/modal-quality.md",
]
artifacts = hashes(out)
artifacts.update({p.relative_to(root).as_posix(): sha(p) for p in docs})
(out / "artifact-checksums.json").write_text(json.dumps(artifacts, indent=2) + "\n", encoding="utf-8")
print(json.dumps(dict(status="PARTIAL", subphase_status="READY_FOR_REVIEW", passed=len(cases), new_modal_checks=len(modal_cases), predecessor_files=len(baseline["predecessor"]), artifact_count=len(artifacts))))
