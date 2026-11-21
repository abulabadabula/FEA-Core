"""Index existing R07 receipts and audit frozen source; never runs solvers or deletes data."""

import hashlib
import json
import re
import shutil
from collections import Counter
from pathlib import Path

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[3]
BACKEND = ROOT / "backend"
KINDS = ("floor", "eccentric", "body", "modified", "rigid-uniform", "columns", "building")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hashes(paths):
    return {p.relative_to(ROOT).as_posix(): sha(p) for p in sorted(paths) if p.is_file()}


counter = Counter()
rounds, final_paths = {}, {}
for origin in sorted((BACKEND / ".pg-test").glob("run-*"), key=lambda p: p.stat().st_mtime_ns):
    if not (origin / "result.json").is_file():
        continue
    result = read(origin / "result.json")
    selected = result.get("selected_test_paths", [])
    if not selected or not all("test_r07_" in p for p in selected):
        continue
    if "connected_browser" in selected[0]:
        role = "browser-" + re.search(r"\[([^\]]+)\]$", selected[0])[1]
    elif "invalid_spatial" in selected[0]:
        role = "rejections"
    else:
        role = "production-" + "-".join(sorted(re.search(r"\[([^\]]+)\]$", p)[1] for p in selected))
    counter[role] += 1
    name = f"{role}-round{counter[role]}"
    target = OUT / name
    target.mkdir(exist_ok=True)
    for filename in ("result.json", "pytest.log", "pytest.xml", "native-profile.json"):
        if (origin / filename).is_file():
            shutil.copy2(origin / filename, target / filename)
    passed = (
        result["exit_code"] == 0 and not result["timed_out"] and (target / "pytest.xml").is_file()
    )
    rounds[name] = dict(
        original_run=origin.relative_to(ROOT).as_posix(),
        result=result,
        interpretation="passed independent round"
        if passed
        else "failed/incomplete; not counted as passed",
    )
    if passed:
        final_paths[role] = target

required = [
    "production-eccentric-floor",
    "production-body-modified-rigid-uniform",
    "production-building-columns",
    "rejections",
    "browser-floor",
    "browser-body",
    "browser-building",
]
assert all(role in final_paths for role in required), "Required R07 runtime evidence incomplete"
source = {p.relative_to(BACKEND).as_posix(): sha(p) for p in (BACKEND / "src").rglob("*.py")}
profiles = {"regression": read(OUT / "regression-native.json")}
profiles.update({role: read(final_paths[role] / "native-profile.json") for role in required})
for profile in profiles.values():
    assert (
        profile["frozen_source"]
        and profile["source_sha256"] == profile["source_sha256_at_end"] == source
    )
    assert not profile["vendor_modules_imported"] and profile["exit_code"] == 0
    assert profile["lock_sha256"] == sha(BACKEND / "uv.lock")
previous = read(BACKEND / "examples/native-completion/R06/acceptance.json")
changed = sorted(p for p, h in source.items() if previous["source_sha256"].get(p) != h)
assert changed == ["src/fea_backend/cli.py", "src/fea_backend/preprocessing/importers/frontend.py"]
legacy = read(BACKEND / "examples/native-completion/R01/baseline.json")["legacy_adapter_sha256"]
assert all(sha(ROOT / p) == h for p, h in legacy.items())
for group in ("schema_sha256", "lock_sha256"):
    assert all(sha(ROOT / p) == h for p, h in previous[group].items())
browser = {}
for kind in ("floor", "body", "building"):
    receipt = read(OUT / f"browser-{kind}.json")
    assert receipt["status"] == "passed" and not receipt["external"] and not receipt["pageErrors"]
    assert (
        receipt["refreshRecovered"]
        and receipt["editsKeepFrozenResult"]
        and receipt["frozenSamplesRetained"]
    )
    assert receipt["worker_cli"] == dict(exit_code=0, status="processed", job_id=receipt["jobId"])
    target = final_paths["browser-" + kind]
    runtime = read(target / "result.json")
    assert runtime["periodic_traceback_seconds"] == 0 and runtime["test_timeout_seconds"] == 300
    for suffix in ("json", "png"):
        shutil.copy2(OUT / f"browser-{kind}.{suffix}", target / f"browser.{suffix}")
    browser[kind] = receipt["float64_check"]
assert read(OUT / "browser-body.json")["endZoneModifierUndoRedo"]
assert read(OUT / "browser-building.json")["buildingExplicitInputUndoRedo"]
assert read(OUT / "browser-building.json")["componentControlsVisible"]
assert read(OUT / "browser-building.json")["pierInterfacesVisible"]
assert read(OUT / "browser-building.json")["verticalSettlementEntered"]
assert read(OUT / "browser-building.json")["vertical_settlement"]["absolute_error"] < 1e-12
production = {}
for kind in KINDS:
    receipts = sorted(OUT.glob(f"production-{kind}-*.json"), key=lambda p: p.stat().st_mtime_ns)
    assert receipts
    production[kind] = read(receipts[-1])
    assert production[kind]["quality"] == "passed" and production[kind]["process_exit_code"] == 0
    assert read(OUT / f"physics-{kind}.json")["quality"] == "passed"
for fault, code, pointer in (
    ("physical-reference-dof", "MPC_INACTIVE_DOF", "/constraints"),
    ("duplicate", "MPC_REDUNDANT_EQUATION", "/constraints"),
    ("dependent", "MPC_REDUNDANT_EQUATION", "/constraints"),
    ("conflict", "MPC_CONFLICT", "/constraints"),
    ("pier-story", "BUILDING_DEFINITION_INVALID", "/building"),
    ("cut", "BUILDING_DEFINITION_INVALID", "/building"),
):
    assert any(
        i["code"] == code and i["pointer"] == pointer
        for i in read(OUT / f"rejection-{fault}.json")["issues"]
    )
building_receipts = sorted(
    OUT.glob("production-building-*.json"), key=lambda p: p.stat().st_mtime_ns
)
assert any(
    p["node_id"] == "node:1" and p["dof"] == "UZ" and p["value"] == -1e-5
    for p in read(building_receipts[-1])["prescribed_displacements"]
)
installed = json.loads((OUT / "installed.log").read_text(encoding="utf-8").splitlines()[-1])
assert installed["installed_sources_equal"] == len(source) == 268
assert installed["isolated_native_child"] and not installed["vendor_modules_imported"]
installed_connected = read(OUT / "installed-connected.json")
assert not installed_connected["vendor_modules_imported"]
assert installed_connected["installed_source_sha256"] == source
assert {r["kind"] for r in installed_connected["cli"]} == {
    "floor",
    "body",
    "rigid-uniform",
    "building",
}
assert all(r["quality"] == "passed" and r["exit_code"] == 0 for r in installed_connected["cli"])
installed_building = next(r for r in installed_connected["cli"] if r["kind"] == "building")
assert installed_building["input_prescribed_displacements"] != sorted(
    installed_building["input_prescribed_displacements"], key=lambda p: (p["node_id"], p["dof"])
)
frontend_log = (OUT / "frontend.log").read_text(encoding="utf-8")
assert re.search(r"tests\s+93\b", frontend_log) and re.search(r"pass\s+93\b", frontend_log)
assert re.search(r"fail\s+0\b", frontend_log) and re.search(r"skipped\s+0\b", frontend_log)
assert "built in" in (OUT / "build.log").read_text(encoding="utf-8")
for platform in ("win32", "linux"):
    assert "Success: no issues found in 268 source files" in (
        OUT / f"mypy-{platform}.log"
    ).read_text(encoding="utf-8")
assert "All checks passed!" in (OUT / "ruff.log").read_text(encoding="utf-8")
assert "already formatted" in (OUT / "format.log").read_text(encoding="utf-8")
drivers = {BACKEND / p.split("::")[0] for p in profiles["regression"]["selected"]}
drivers.update((BACKEND / "tests/integration/db").glob("*r07*.py"))
drivers.update((ROOT / "frontend/tests").glob("*.mjs"))
drivers.update(
    BACKEND / p
    for p in (
        "tests/conftest.py",
        "tests/r07_cases.py",
        "tests/integration/db/test_http_jobs.py",
        "tests/integration/db/test_web_workspace.py",
        "scripts/browser_connected_acceptance.mjs",
        "scripts/run_postgres_tests.py",
        "scripts/smoke_installed.py",
        "scripts/smoke_r07_installed.py",
    )
)
records = [
    ROOT / p
    for p in (
        "plans/native-completion-2026-11-01/EXECUTION_STATUS.md",
        "plans/native-completion-2026-11-01/development-log.md",
        "plans/native-completion-2026-11-01/implementation-notes/R07.md",
        "backend/implementation-status.md",
        "backend/development-log.md",
        "backend/Agent.md",
        "backend/Architecture.md",
        "backend/README.md",
        "backend/docs/connected-static-workflow.md",
        "frontend/README.md",
    )
]
assert all(p.is_file() for p in records)
value = dict(
    date="2026-11-05",
    step="R07",
    status="READY_FOR_REVIEW",
    scope=(
        "A explicit spatial connections/rigid ends/effective stiffness; "
        "B explicit building and pier static summaries; Windows small-model functional rounds"
    ),
    final_profiles={
        name: {
            key: p[key]
            for key in (
                "platform",
                "totals",
                "frozen_source",
                "vendor_modules_imported",
                "deselected",
                "legacy_files_excluded_before_import",
                "optional_suites_enabled",
            )
        }
        for name, p in profiles.items()
    },
    final_rounds={role: target.name for role, target in final_paths.items()},
    rounds=rounds,
    frontend=dict(tests=93, failed=0, skipped=0, local_build="passed", generated_types=254),
    static_checks=dict(
        ruff="passed",
        strict_mypy_sources=268,
        strict_mypy_platforms=["win32", "linux"],
        contract_drift=False,
    ),
    earlier_physics_rounds={
        name: read(OUT / f"{name}-native.json")["totals"]
        for name in ("initial", "round2", "round3", "round4")
    },
    browser_diagnostic_profile=dict(
        periodic_traceback_seconds=0,
        fatal_fault_handler="enabled",
        runner_deadline_seconds=300,
        browser_subprocess_seconds=180,
        normal_ui_wait_seconds=30,
        result_wait_seconds=90,
        worker_cli_deadline_seconds=45,
        interpretation="R02 reliability remains PARTIAL; no relaxed physical or runtime limit",
    ),
    numeric_browser=browser,
    numeric_formal_production=production,
    numeric_physics={kind: read(OUT / f"physics-{kind}.json") for kind in KINDS},
    installed=installed,
    installed_connected=installed_connected,
    limitations=[
        "R02 PARTIAL: prior Windows access violations/full-suite timeout remain unresolved",
        "Separate fresh runtime groups, no combined passing-session claim",
        "Selected regression only; full native/PostgreSQL roots NOT RUN",
        "Linux runtime, cloud/remote CI, concurrency/long-duration and engineering scale NOT RUN",
        "Explicit Cartesian matching meshes and existing linearized rigid/elastic theory only",
        "Historical vendor tests excluded before import, not counted passed",
        "R08 NOT_STARTED; no commit/push/deployment",
    ],
    source_sha256=source,
    changed_backend_source_from_R06=changed,
    legacy_adapter_sha256=legacy,
    lock_sha256=hashes([BACKEND / "uv.lock", ROOT / "frontend/package-lock.json"]),
    schema_sha256=hashes((BACKEND / "contracts").glob("*.json")),
    wheel=hashes((BACKEND / ".tools/native-completion-r07").glob("*.whl")),
    frontend_source_sha256=hashes((ROOT / "frontend/src").rglob("*")),
    changed_frontend_source_from_R06=sorted(
        p
        for p, h in hashes((ROOT / "frontend/src").rglob("*")).items()
        if previous["frontend_source_sha256"].get(p) != h
    ),
    frontend_build_sha256=hashes((ROOT / "frontend/dist").rglob("*")),
    test_driver_sha256=hashes(drivers),
    record_sha256=hashes(records),
    artifact_sha256=hashes(p for p in OUT.rglob("*") if p.name != "acceptance.json"),
    next="R08",
)
(OUT / "acceptance.json").write_text(
    json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
)
print(
    json.dumps(
        dict(
            status=value["status"],
            source_files=len(source),
            changed=changed,
            profiles={n: p["totals"] for n, p in profiles.items()},
            legacy_adapters_unchanged=len(legacy),
        )
    )
)
