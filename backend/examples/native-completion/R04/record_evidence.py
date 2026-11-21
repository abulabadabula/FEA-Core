"""Rebuild this local acceptance index; never deletes test data or executes solvers."""

import hashlib
import json
import shutil
import tempfile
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
    "http-round-1": "f8ed035f55ac4f54b4a29eade4b16a50",
    "http-round-2": "4097d17e0d2a4d0582e1cad6c7f1951a",
    "http-round-3": "82fd4f29a2074bfc8057eb0e7c59e4f3",
    "browser-round-1": "0bc85711efb645a9af51722cd68ffd75",
    "browser-round-2": "27ce9fa6c0a44ff6a3f1075d74fb01ed",
    "browser-round-3": "303383b2ede2434d880f83f73de8260f",
    "browser-round-4": "edd67e4fe35249c6b41daaf95c30c7bd",
    "browser-round-5": "9186ec492cb342b9aff2caaf57f8a217",
}
rounds = {}
for name, run_id in runs.items():
    origin = BACKEND / ".pg-test" / ("run-" + run_id)
    target = OUT / name
    target.mkdir(exist_ok=True)
    for file in ("pytest.xml", "pytest.log", "native-profile.json", "result.json"):
        if (origin / file).is_file():
            shutil.copy2(origin / file, target / file)
    rounds[name] = {
        "original_run": origin.relative_to(ROOT).as_posix(),
        "result": read(target / "result.json"),
    }

# Receipts from successful prior/final browser runs remain distinct.
for number, job in (
    (4, "f8b7133a-31f8-47c8-a9c6-dfd8dbd53f47"),
    (5, "1792d136-ebf2-4b87-bae5-214b365a633c"),
):
    for path in (Path(tempfile.gettempdir()) / "pytest-of-CSEen").glob(
        "pytest-*/test_r04_area_capabilities_loc0/browser.json"
    ):
        if read(path).get("jobId") == job:
            for name in ("browser.json", "browser.png"):
                shutil.copy2(path.parent / name, OUT / f"browser-round-{number}" / name)

regression = read(OUT / "regression-native.json")
http = read(OUT / "http-round-3/native-profile.json")
browser = read(OUT / "browser-round-5/native-profile.json")
profiles = {"regression": regression, "http": http, "browser": browser}
source = {p.relative_to(BACKEND).as_posix(): sha(p) for p in (BACKEND / "src").rglob("*.py")}
for profile in profiles.values():
    assert profile["frozen_source"] and profile["source_sha256"] == source
    assert profile["vendor_modules_imported"] == [] and profile["exit_code"] == 0
baseline = read(BACKEND / "examples/native-completion/R01/baseline.json")
legacy = baseline["legacy_adapter_sha256"]
assert all(sha(ROOT / path) == digest for path, digest in legacy.items())
assert regression["lock_sha256"] == sha(BACKEND / "uv.lock")
previous = read(BACKEND / "examples/native-completion/R03/acceptance.json")
changed = [p for p, digest in source.items() if previous["source_sha256"].get(p) != digest]
drivers = {BACKEND / item.split("::")[0] for item in regression["selected"]}
drivers.update(
    BACKEND / item
    for item in (
        "tests/conftest.py",
        "tests/integration/db/test_web_workspace.py",
        "tests/integration/db/test_r04_http.py",
        "tests/integration/db/test_r04_browser.py",
        "scripts/browser_contracts_acceptance.mjs",
        "scripts/run_postgres_tests.py",
    )
)
drivers.update((ROOT / "frontend/tests").glob("*.mjs"))
receipt = read(OUT / "browser.json")
installed = json.loads((OUT / "installed.log").read_text(encoding="utf-8").splitlines()[-1])
records = [
    ROOT / p
    for p in (
        "plans/native-completion-2026-11-01/EXECUTION_STATUS.md",
        "plans/native-completion-2026-11-01/development-log.md",
        "plans/native-completion-2026-11-01/implementation-notes/R04.md",
        "backend/implementation-status.md",
        "backend/development-log.md",
        "backend/docs/static-plan-contracts.md",
    )
]
value = dict(
    date="2026-11-04",
    step="R04",
    status="READY_FOR_REVIEW",
    scope="Existing native static contracts and Windows local small-model frontend workflow",
    final_profiles={
        name: {
            k: p[k]
            for k in (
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
    seconds=dict(regression=153.70, http=16.97, browser=29.67),
    rounds=rounds,
    preflight_failures=["Initial log redirection before creating R04 directory; no tests ran"],
    earlier_rounds=dict(
        initial="15 errors: test registry omitted explicit native allowlist",
        round2="15 passed before shell analytic checks; final 631 includes these checks",
        http1="4 failed: missing fixture schema_version and incorrect missing-J assertion",
        http2="3 passed/1 failed: find exact-engine issue by code/pointer after compiler warning",
        browser1="Workspace lazy load not awaited before toolbar count",
        browser2=(
            "Missing fixture areaSections/combinations; import rejected. "
            "Pending response promise prevented complete browser JSON/PNG"
        ),
        browser3="No-op Inspect on global issue; fixed to show for resolvable entities only",
        browser4="Passed 24.52s; browser5 separately persists float64 error and screenshot",
    ),
    frontend=dict(tests=80, failed=0, skipped=0, local_build="passed", generated_types=254),
    static_checks=dict(
        ruff="passed",
        formatted_files=409,
        strict_mypy_sources=268,
        strict_mypy_platforms=["win32", "linux"],
        contract_drift=False,
    ),
    numeric=receipt["float64_check"],
    installed=installed,
    limitations=[
        "R02 PARTIAL: prior Windows long-session access violations and full-round CLI timeout",
        "Selected 631-test regression only; not full native root or full PostgreSQL suite",
        "Linux runtime, remote CI, cloud, concurrency, long-running/engineering scale NOT RUN",
        "Historical vendor suites excluded before import and never counted as passed",
        "R05 onward NOT_STARTED; optional X topics NOT_SELECTED; no commit/push/deployment",
    ],
    source_sha256=source,
    changed_backend_source_from_R03=changed,
    legacy_adapter_sha256=legacy,
    lock_sha256=hashes([BACKEND / "uv.lock", ROOT / "frontend/package-lock.json"]),
    wheel=hashes((BACKEND / ".tools/native-completion-r04").glob("*.whl")),
    schema_sha256=hashes((BACKEND / "contracts").glob("*.json")),
    frontend_source_sha256=hashes((ROOT / "frontend/src").rglob("*")),
    frontend_build_sha256=hashes((ROOT / "frontend/dist").rglob("*")),
    test_driver_sha256=hashes(drivers),
    record_sha256=hashes(records),
    artifact_sha256=hashes(p for p in OUT.rglob("*") if p.name != "acceptance.json"),
    next="R05",
)
(OUT / "acceptance.json").write_text(
    json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
)
print(
    json.dumps(
        dict(
            status=value["status"],
            source_files=len(source),
            changed_files=len(changed),
            profiles={n: p["totals"] for n, p in profiles.items()},
            vendor_adapter_unchanged=len(legacy),
            numeric=value["numeric"],
        )
    )
)
