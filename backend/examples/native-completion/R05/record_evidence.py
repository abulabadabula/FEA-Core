"""Index existing R05 evidence; never execute a solver or remove database data."""

import hashlib
import json
import shutil
from pathlib import Path

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[3]
BACKEND = ROOT / "backend"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hashes(paths):
    return {p.relative_to(ROOT).as_posix(): sha(p) for p in sorted(paths) if p.is_file()}


runs = {
    "production-round-1": "9ad7adb979a1427b8da914d09e17093b",
    "production-round-2": "329ecc3d684445079622a1900a9821d2",
    "production-round-3": "1ff252655682450d82037a0aabcace0d",
    "failures-round-1": "e75260c14b7d4ff2bfc2dab131caaeda",
    "failures-round-2": "80f35667c5ad47519c679dac91621d8d",
    "failures-round-3": "5f7fdbb0833245b9b65d7f8dcaa45931",
    "browser-round-1": "39ba7247354e4a7fab2cf13fd23cbed2",
    "browser-round-2": "d0f2ee9442544337b852bb57d86935d8",
    "browser-round-3": "67e959f0a55c4a15bce8ae0872fef395",
    "browser-round-4": "12596b40dc3f43e3866a938bcd9f40e2",
    "browser-2d-round-5": "1d65fdaec85a44e98c503c4a18fb96a1",
    "browser-3d-round-6": "f3d9f8d7dff2431c9da287c08aae8c53",
    "browser-3d-round-7": "5a45130b58ad4925b0c4e157105d2e18",
    "browser-2d-round-8": "61b61274bff84d67a49662752364c16c",
}
rounds = {}
for name, run_id in runs.items():
    origin = BACKEND / ".pg-test" / ("run-" + run_id)
    target = OUT / name
    target.mkdir(exist_ok=True)
    for file in ("pytest.xml", "pytest.log", "native-profile.json", "result.json"):
        if (origin / file).is_file():
            shutil.copy2(origin / file, target / file)
    result = read(target / "result.json")
    rounds[name] = {
        "original_run": origin.relative_to(ROOT).as_posix(),
        "result": result,
        "complete_junit": (target / "pytest.xml").is_file(),
        "interpretation": (
            "passed independent round"
            if result["exit_code"] == 0 and (target / "pytest.xml").is_file()
            else "failed or incomplete; never counted as passed"
        ),
    }

for dimension, number in ((2, 8), (3, 7)):
    for suffix in ("json", "png"):
        shutil.copy2(
            OUT / f"browser-{dimension}d.{suffix}",
            OUT / f"browser-{dimension}d-round-{number}" / f"browser.{suffix}",
        )

profiles = {"regression": read(OUT / "regression-native.json")}
for name in ("production-round-3", "failures-round-3", "browser-2d-round-8", "browser-3d-round-7"):
    profiles[name] = read(OUT / name / "native-profile.json")
source = {p.relative_to(BACKEND).as_posix(): sha(p) for p in (BACKEND / "src").rglob("*.py")}
for profile in profiles.values():
    assert profile["frozen_source"]
    assert profile["source_sha256"] == profile["source_sha256_at_end"] == source
    assert profile["vendor_modules_imported"] == [] and profile["exit_code"] == 0
    assert profile["lock_sha256"] == sha(BACKEND / "uv.lock")
assert len(source) == 268
baseline = read(BACKEND / "examples/native-completion/R01/baseline.json")
legacy = baseline["legacy_adapter_sha256"]
assert all(sha(ROOT / path) == digest for path, digest in legacy.items())
previous = read(BACKEND / "examples/native-completion/R04/acceptance.json")
changed = sorted(p for p, digest in source.items() if previous["source_sha256"].get(p) != digest)
assert changed == [
    "src/fea_backend/infrastructure/db/results.py",
    "src/fea_backend/preprocessing/importers/frontend.py",
]
for path, digest in previous["lock_sha256"].items():
    assert sha(ROOT / path) == digest

drivers = {BACKEND / item.split("::")[0] for item in profiles["regression"]["selected"]}
drivers.update((BACKEND / "tests/integration/db").glob("*r05*.py"))
drivers.update(
    BACKEND / name
    for name in (
        "tests/conftest.py",
        "tests/r05_cases.py",
        "tests/integration/db/test_web_workspace.py",
        "tests/integration/db/test_workers.py",
        "scripts/browser_frames_acceptance.mjs",
        "scripts/run_postgres_tests.py",
        "scripts/smoke_installed.py",
    )
)
drivers.update((ROOT / "frontend/tests").glob("*.mjs"))
receipts = {f"{d}d": read(OUT / f"browser-{d}d.json") for d in (2, 3)}
for receipt in receipts.values():
    assert receipt["status"] == "passed" and not receipt["external"] and not receipt["pageErrors"]
    assert receipt["reviewedCaseIds"] == ["combination:1"]
numeric_files = [
    OUT / "production-2d-78ce8417-8f84-48e1-9e77-3ce7dfcc8bbb.json",
    OUT / "production-3d-0047ea95-12a8-424e-a593-bb4b6282b07d.json",
]
measurements = {p.name: read(p) for p in numeric_files}
assert sum(len(p["measurements"]) for p in measurements.values()) == 72
installed = json.loads((OUT / "installed.log").read_text(encoding="utf-8").splitlines()[-1])
assert installed["installed_sources_equal"] == 268 and installed["isolated_native_child"]
assert installed["vendor_modules_imported"] == []
records = [
    ROOT / name
    for name in (
        "plans/native-completion-2026-11-01/EXECUTION_STATUS.md",
        "plans/native-completion-2026-11-01/development-log.md",
        "plans/native-completion-2026-11-01/implementation-notes/R05.md",
        "backend/implementation-status.md",
        "backend/development-log.md",
        "backend/Architecture.md",
        "backend/Agent.md",
        "backend/docs/frame-static-workflow.md",
        "backend/docs/native-3d.md",
    )
]
value = dict(
    date="2026-11-04",
    step="R05",
    status="READY_FOR_REVIEW",
    scope="Existing EB frame static workflow; Windows local small-model independent rounds",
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
    seconds={
        "regression": 152.07,
        "production-round-3": 76.98,
        "failures-round-3": 111.13,
        "browser-2d-round-8": 75.57,
        "browser-3d-round-7": 102.83,
    },
    rounds=rounds,
    earlier_rounds={
        "physics1": "9 failed/4 passed: missing explicit source gravity",
        "physics2": "13 failed: nonexistent Reader.vector call; replaced with finite list reader",
        "physics3": "7 failed/6 passed: wrong test ResultBundle binding; use manifest",
        "physics4": "13 passed; final adds three gravity negatives",
        "typescript_initial": "RZ includes inferred never; fixed arrays/runtime validation",
        "production1": "2 passed/2 failed: query local dy and bounded stored member station",
        "production2": "4 passed before cancellation publication fix",
        "failures1": "6 passed",
        "failures2": "6 passed/1 failed: REAL cancellation committed before publication bug",
        "browser1": "C0000005; no complete JUnit",
        "browser2": "2 failed: cancel response timing and Edge/CDP response-body read",
        "browser3": "2 passed/106.24s before publisher fix; 2D extra JSON/PNG not retained",
        "browser4": "2D log passed then C0000005 entering 3D; no complete JUnit",
        "browser5": "Independent 2D passed before final default-case fix",
        "browser6": "Independent 3D failed: effect overwrote chosen combination with case:1",
        "before-publication-fix": "436 passed regression and prior wheel preserved separately",
    },
    frontend=dict(tests=86, failed=0, skipped=0, local_build="passed", generated_types=254),
    static_checks=dict(
        ruff="passed",
        formatted_files=417,
        strict_mypy_sources=268,
        strict_mypy_platforms=["win32", "linux"],
        contract_drift=False,
    ),
    numeric={
        "browser": {name: receipt["float64_check"] for name, receipt in receipts.items()},
        "formal_production_measurement_files": hashes(numeric_files),
        "formal_production_components": 72,
    },
    installed=installed,
    limitations=[
        "R02 PARTIAL: Windows combined/long-session access violations; earlier CLI timeout",
        "Browser dimensions pass in separate fresh processes/clusters, not one combined green run",
        "Selected regression only; full native root and full PostgreSQL suite NOT RUN",
        "Linux runtime, remote CI, cloud, concurrency/long-running/engineering scale NOT RUN",
        "Existing EB frame subset only; complex MPC/shell/dynamics not certified by R05",
        "Historical vendor suites excluded before import; never counted as passed",
        "Browser3 2D extra JSON/PNG overwritten; original full JUnit/manifest retained",
        "R06 onward NOT_STARTED; optional X topics NOT_SELECTED; no commit/push/deployment",
    ],
    source_sha256=source,
    changed_backend_source_from_R04=changed,
    legacy_adapter_sha256=legacy,
    lock_sha256=hashes([BACKEND / "uv.lock", ROOT / "frontend/package-lock.json"]),
    wheel=hashes((BACKEND / ".tools/native-completion-r05").glob("*.whl")),
    schema_sha256=hashes((BACKEND / "contracts").glob("*.json")),
    frontend_source_sha256=hashes((ROOT / "frontend/src").rglob("*")),
    frontend_build_sha256=hashes((ROOT / "frontend/dist").rglob("*")),
    test_driver_sha256=hashes(drivers),
    record_sha256=hashes(records),
    artifact_sha256=hashes(p for p in OUT.rglob("*") if p.name != "acceptance.json"),
    next="R06",
)
(OUT / "acceptance.json").write_text(
    json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
)
print(
    json.dumps(
        dict(
            status=value["status"],
            source_files=len(source),
            changed_files=changed,
            profiles={name: p["totals"] for name, p in profiles.items()},
            legacy_adapters_unchanged=len(legacy),
            formal_components=72,
        )
    )
)
