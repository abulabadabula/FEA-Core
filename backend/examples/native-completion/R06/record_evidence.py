"""Rebuild R06's local evidence index; no solver execution or database deletion."""

import hashlib
import json
import re
import shutil
from collections import Counter
from pathlib import Path

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[3]
BACKEND = ROOT / "backend"
KINDS = (
    "plane-stress",
    "plane-strain",
    "membrane",
    "plate-thin",
    "shell-thin",
    "shell-thick",
    "mixed",
)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hashes(paths):
    return {p.relative_to(ROOT).as_posix(): sha(p) for p in sorted(paths) if p.is_file()}


counter = Counter()
rounds = {}
final_paths = {}
for origin in sorted((BACKEND / ".pg-test").glob("run-*"), key=lambda p: p.stat().st_mtime_ns):
    result_path = origin / "result.json"
    if not result_path.is_file():
        continue
    result = read(result_path)
    selected = result.get("selected_test_paths", [])
    if not selected or not all("test_r06_" in path for path in selected):
        continue
    if "test_r06_surfaces_browser.py" in selected[0]:
        kind = re.search(r"\[([^\]]+)\]$", selected[0])[1]
        role = "browser-" + kind
    elif "unverified_surface" in selected[0]:
        role = "rejections"
    else:
        kinds = {re.search(r"\[([^\]]+)\]$", p)[1] for p in selected}
        role = (
            "production-plane"
            if kinds == {"plane-stress", "plane-strain"}
            else "production-surface-a"
            if kinds == {"membrane", "plate-thin"}
            else "production-surface-b"
            if kinds == {"shell-thin", "shell-thick", "mixed"}
            else "production-" + "-".join(sorted(kinds))
        )
    counter[role] += 1
    name = f"{role}-round{counter[role]}"
    target = OUT / name
    target.mkdir(exist_ok=True)
    for file in ("pytest.xml", "pytest.log", "native-profile.json", "result.json"):
        if (origin / file).is_file():
            shutil.copy2(origin / file, target / file)
    complete = (target / "pytest.xml").is_file()
    passed = result["exit_code"] == 0 and not result["timed_out"] and complete
    rounds[name] = dict(
        original_run=origin.relative_to(ROOT).as_posix(),
        result=result,
        complete_junit=complete,
        interpretation="passed independent round"
        if passed
        else "failed/incomplete; not counted as passed",
    )
    if passed:
        final_paths[role] = target

required = ["production-plane", "production-surface-a", "production-surface-b", "rejections"]
required += ["browser-" + kind for kind in KINDS]
assert all(role in final_paths for role in required), "Required runtime evidence still incomplete"
profiles = {"regression": read(OUT / "regression-native.json")}
profiles.update({role: read(final_paths[role] / "native-profile.json") for role in required})
source = {p.relative_to(BACKEND).as_posix(): sha(p) for p in (BACKEND / "src").rglob("*.py")}
for profile in profiles.values():
    assert profile["frozen_source"]
    assert profile["source_sha256"] == profile["source_sha256_at_end"] == source
    assert profile["vendor_modules_imported"] == [] and profile["exit_code"] == 0
    assert profile["lock_sha256"] == sha(BACKEND / "uv.lock")
previous = read(BACKEND / "examples/native-completion/R05/acceptance.json")
changed = sorted(p for p, h in source.items() if previous["source_sha256"].get(p) != h)
assert changed == ["src/fea_backend/preprocessing/importers/frontend.py"]
legacy = read(BACKEND / "examples/native-completion/R01/baseline.json")["legacy_adapter_sha256"]
assert all(sha(ROOT / p) == h for p, h in legacy.items())
for group in ("lock_sha256", "schema_sha256"):
    assert all(sha(ROOT / p) == h for p, h in previous[group].items())
receipts = {}
for kind in KINDS:
    receipt = read(OUT / f"browser-{kind}.json")
    assert receipt["status"] == "passed" and not receipt["external"] and not receipt["pageErrors"]
    assert receipt["kind"] == kind and receipt["worker_cli"]["job_id"] == receipt["jobId"]
    assert receipt["samplingVisible"] and receipt["frozenSamplesRetained"]
    receipts[kind] = receipt["float64_check"]
    target = final_paths["browser-" + kind]
    runtime = read(target / "result.json")
    assert runtime["periodic_traceback_seconds"] == 0 and runtime["test_timeout_seconds"] == 300
    for suffix in ("json", "png"):
        shutil.copy2(OUT / f"browser-{kind}.{suffix}", target / f"browser.{suffix}")
production = {}
for kind in KINDS:
    files = sorted(OUT.glob(f"production-{kind}-*.json"), key=lambda p: p.stat().st_mtime_ns)
    assert files
    data = read(files[-1])
    assert data["quality"] == "passed" and data["process_exit_code"] == 0
    production[kind] = {
        key: data[key] for key in ("component", "unit", "expected", "actual", "absolute_error")
    }
installed = json.loads((OUT / "installed.log").read_text(encoding="utf-8").splitlines()[-1])
assert installed["installed_sources_equal"] == len(source) == 268
assert installed["vendor_modules_imported"] == [] and installed["isolated_native_child"]
installed_surfaces = read(OUT / "installed-surfaces.json")
assert installed_surfaces["vendor_modules_imported"] == []
assert {c["kind"] for c in installed_surfaces["cli"]} == {"plane-stress", "shell-thick", "mixed"}
assert all(c["quality"] == "passed" for c in installed_surfaces["cli"])
drivers = {BACKEND / item.split("::")[0] for item in profiles["regression"]["selected"]}
drivers.update((BACKEND / "tests/integration/db").glob("*r06*.py"))
drivers.update(
    BACKEND / path
    for path in (
        "tests/conftest.py",
        "tests/r06_cases.py",
        "tests/integration/db/test_http_jobs.py",
        "tests/integration/db/test_workers.py",
        "tests/integration/db/test_web_workspace.py",
        "scripts/browser_surfaces_acceptance.mjs",
        "scripts/run_postgres_tests.py",
        "scripts/smoke_installed.py",
        "scripts/smoke_r06_installed.py",
    )
)
drivers.update((ROOT / "frontend/tests").glob("*.mjs"))
records = [
    ROOT / path
    for path in (
        "plans/native-completion-2026-11-01/EXECUTION_STATUS.md",
        "plans/native-completion-2026-11-01/development-log.md",
        "plans/native-completion-2026-11-01/implementation-notes/R06.md",
        "backend/implementation-status.md",
        "backend/development-log.md",
        "backend/Agent.md",
        "backend/Architecture.md",
        "backend/docs/surface-static-workflow.md",
        "backend/docs/native-planar-surfaces.md",
        "backend/docs/native-surface-behaviors.md",
    )
]
assert all(p.is_file() for p in records)
value = dict(
    date="2026-11-05",
    step="R06",
    status="READY_FOR_REVIEW",
    scope="Existing Cartesian plane/surface static; Windows small-model independent rounds",
    final_profiles={
        name: {
            key: profile[key]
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
        for name, profile in profiles.items()
    },
    final_rounds={role: target.name for role, target in final_paths.items()},
    rounds=rounds,
    earlier_rounds=dict(
        physics_initial="16 failed/5 passed: missing service default PostprocessSettings in test",
        physics_round2="21 passed/10.30s; actual source/TS builder/frozen native solve",
        source_units="10 passed/9.05s; independent source body/traction/self-weight force/moment",
        browser_plane_stress1="Driver required omitted reject default; cleanup C0000005, no JUnit",
        browser_plane_stress2=(
            "1 failed/81.83s after solve/samples/refresh; real 2D tree selection kept analysis "
            "over inspector. Fixed UI and driver reopens analysis after editing."
        ),
        browser_plane_stress3="C0000005 during worker/heartbeat; no full JUnit or new GUI receipt",
        browser_plane_stress4="Worker CLI isolated; C0000005 at timed dump; no full JUnit",
        installed_surfaces_initial="CLI numeric checks passed; test compared tuple to list",
    ),
    frontend=dict(tests=89, failed=0, skipped=0, local_build="passed", generated_types=254),
    browser_diagnostic_profile=dict(
        periodic_traceback_seconds=0,
        fatal_fault_handler="enabled",
        runner_deadline_seconds=300,
        browser_subprocess_seconds=180,
        normal_ui_wait_seconds=30,
        result_wait_seconds=90,
        worker_cli_deadline_seconds=45,
        default_runner_periodic_traceback_seconds=30,
        interpretation="Functional diagnostic control; not proof that R02 reliability is resolved",
    ),
    static_checks=dict(
        ruff="passed",
        formatted_files=425,
        strict_mypy_sources=268,
        strict_mypy_platforms=["win32", "linux"],
        contract_drift=False,
    ),
    numeric=dict(browser=receipts, formal_production=production),
    installed=installed,
    installed_surfaces=installed_surfaces,
    limitations=[
        "R02 PARTIAL: Windows access violations including failed browser cleanup reproduced",
        "Runtime groups/browser kinds run separately; no combined passing-session claim",
        "Selected native regression only; full native root and full PostgreSQL suite NOT RUN",
        "Linux runtime, remote CI, cloud, concurrency/long-running/engineering scale NOT RUN",
        "Cartesian matching meshes only; Adini rectangles; no new geometry/theory/tie/drilling",
        "Historical vendor suites excluded before import and never counted as passed",
        "R07 onward NOT_STARTED; optional X topics NOT_SELECTED; no commit/push/deployment",
    ],
    source_sha256=source,
    changed_backend_source_from_R05=changed,
    legacy_adapter_sha256=legacy,
    lock_sha256=hashes([BACKEND / "uv.lock", ROOT / "frontend/package-lock.json"]),
    wheel=hashes((BACKEND / ".tools/native-completion-r06").glob("*.whl")),
    schema_sha256=hashes((BACKEND / "contracts").glob("*.json")),
    frontend_source_sha256=hashes((ROOT / "frontend/src").rglob("*")),
    frontend_build_sha256=hashes((ROOT / "frontend/dist").rglob("*")),
    test_driver_sha256=hashes(drivers),
    record_sha256=hashes(records),
    artifact_sha256=hashes(p for p in OUT.rglob("*") if p.name != "acceptance.json"),
    next="R07",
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
            profiles={name: p["totals"] for name, p in profiles.items()},
            legacy_adapters_unchanged=len(legacy),
        )
    )
)
