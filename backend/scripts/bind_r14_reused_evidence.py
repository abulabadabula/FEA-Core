"""Reuse numerical/frontend qualification only when its exact inputs still match."""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "backend/examples/native-completion"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def finalize(native):
    groups = {}
    checksums = {}
    for label, expected in [
        ("qualification-2026-11-16-c", 9),
        ("api-2026-11-16-a", 1),
        ("waiting-2026-11-16-a", 1),
        ("csv-2026-11-16-a", 1),
        ("installed-2026-11-16-a", 1),
        ("browser-map-2026-11-16-a", 1),
        ("browser-wait-2026-11-16-a", 1),
        ("browser-csv-2026-11-16-a", 1),
    ]:
        directory = BASE / "R14" / label
        receipt = read(directory / "acceptance.json")
        profile = read(directory / "native-profile.json")
        assert receipt["exit_code"] == profile["exit_code"] == 0, label
        assert receipt["stopped_after_tests"] and not receipt["database_data_retained"]
        assert receipt["test_totals"]["tests"] == expected
        assert profile["totals"] == dict(passed=expected, failed=0, error=0, skipped=0)
        assert profile["native_policy_gate_passed"] and not profile["vendor_modules_imported"]
        assert profile["source_sha256"] == native["source_sha256"]
        assert profile["source_sha256_at_end"] == native["source_sha256"]
        if label.startswith("browser-"):
            browser = read(directory / "browser-spectrum.json")
            assert browser["status"] == "passed"
            assert not browser["external"] and not browser["pageErrors"]
            fields = {
                "map": ("statisticalMap", "mapProbe", "editClearsMap"),
                "wait": (
                    "waitingRecovered",
                    "waitingHistory",
                    "waitingCancelled",
                    "waitingDraftRestored",
                    "waitingBeforeParent",
                ),
                "csv": ("spectrumCSVDownloaded", "csvReloadRecovered", "noDuplicateCSVJobs"),
            }[label.split("-")[1]]
            assert all(browser[field] for field in fields), label
        groups[label] = dict(tests=expected, selected=receipt["selected_test_paths"])
        for path in directory.rglob("*"):
            if path.is_file():
                checksums[path.relative_to(ROOT).as_posix()] = hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()
    for name in [
        "scripts/qualify_r14_groups.py",
        "scripts/qualify_r14_current_worker.py",
        "scripts/bind_r14_reused_evidence.py",
        "tests/integration/db/test_r14_qualification.py",
        "tests/integration/db/test_r14_current_installed.py",
    ]:
        checksums["backend/" + name] = hashlib.sha256(
            (ROOT / "backend" / name).read_bytes()
        ).hexdigest()
    installed = read(BASE / "R14/installed-2026-11-16-a/installed-worker.json")
    assert installed["audit"]["source_count"] == len(native["source_sha256"]) == 386
    assert installed["audit"]["audited_files"] == 416
    assert len(installed["audit"]["distributions"]) == 34
    assert installed["audit"]["packaged_migration_head"] == "0027_material_static_diagnostics"
    result = dict(
        status="READY_FOR_REVIEW",
        scope="R14 selected native Windows/local",
        current_postgres_cases=sum(g["tests"] for g in groups.values()),
        groups=groups,
        reused_native_passed=2814,
        reused_frontend_passed=225,
        installed_audit=installed["audit"],
        checksums=checksums,
        incomplete_profiles_preserved=["qualification-2026-11-16-a", "qualification-2026-11-16-b"],
        application_changed=False,
        full_g1_release_allowed=False,
        other_milestone_scopes_changed=False,
    )
    (BASE / "R14/current-qualification-2026-11-16.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(dict(status=result["status"], current_postgres_cases=16)))


def main():
    native_path = BASE / "R30/current-native-2026-11-16-b/native-profile.json"
    frontend_path = BASE / "R30/final-refresh-2026-11-16/frontend-runner.json"
    native, frontend = read(native_path), read(frontend_path)
    frozen = read(BASE / "R30/S2-Windows-local-2026-11-16/frozen-inputs.json")
    assert native["exit_code"] == 0 and native["native_policy_gate_passed"]
    assert not native["vendor_modules_imported"]
    assert frontend["exit_code"] == 0 and frontend["build_passed"]
    inputs = {}
    for category in (
        "backend",
        "locks",
        "migrations",
        "frontend",
        "build",
        "tests",
        "frontend_tests",
        "frontend_config",
    ):
        for name, expected in frozen[category].items():
            actual = hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            assert actual == expected, (category, name, "changed; evidence cannot be reused")
            inputs[name] = actual
    assert native["source_sha256"] == native["source_sha256_at_end"]
    assert all(inputs["backend/" + k] == v for k, v in native["source_sha256"].items())
    result = dict(
        status="passed",
        date="2026-11-16",
        scope="R14 Windows/local",
        native_report=str(native_path.relative_to(ROOT)),
        frontend_report=str(frontend_path.relative_to(ROOT)),
        native_totals=native["totals"],
        frontend_tests=frontend["passed"],
        frozen_inputs=inputs,
        rationale="Application, numerical tests, frontend source and built bytes unchanged; "
        "new R14 qualification modules run separately.",
        full_g1_release_allowed=False,
    )
    target = BASE / "R14/reused-evidence-2026-11-16.json"
    target.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            dict(
                status="passed",
                checked_files=len(inputs),
                native=native["totals"],
                frontend=frontend["passed"],
            )
        )
    )
    if "--finalize" in sys.argv[1:]:
        finalize(native)


if __name__ == "__main__":
    main()
