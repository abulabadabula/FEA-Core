"""Assemble current-source R08 receipts; fail rather than promote an incomplete round."""

import hashlib
import json
import re
import shutil
import sys
from pathlib import Path
from xml.etree import ElementTree

OUT = Path(__file__).resolve().parent
BACKEND = OUT.parents[2]
ROOT = BACKEND.parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def hashes(paths, root):
    return {p.relative_to(root).as_posix(): digest(p) for p in sorted(paths) if p.is_file()}


if "--check" in sys.argv:
    receipt = read(OUT / "acceptance.json")
    checked = 0
    for group in (
        "source_sha256",
        "schema_sha256",
        "frontend_source_sha256",
        "frontend_build_sha256",
        "test_driver_sha256",
        "artifact_sha256",
        "record_sha256",
    ):
        for name, expected in receipt[group].items():
            path = BACKEND / name if group == "source_sha256" else ROOT / name
            assert digest(path) == expected, name
            checked += 1
    for name, expected in receipt["lock_sha256"].items():
        assert digest(ROOT / name) == expected, name
    print(json.dumps(dict(checked=checked, lock_unchanged=True, status="verified")))
    raise SystemExit(0)

source = hashes((BACKEND / "src").rglob("*.py"), BACKEND)
baseline = read(OUT / "baseline.json")
assert all(digest(ROOT / name) == expected for name, expected in baseline["lock_sha256"].items())
profiles = {}
rounds = {}


def profile(name, directory, pg=False):
    value = read(directory / ("native-profile.json" if pg else "regression-native.json"))
    assert value["exit_code"] == 0 and value["native_policy_gate_passed"], name
    assert value["source_sha256"] == value["source_sha256_at_end"] == source, name
    assert value["frozen_source"] and not value["vendor_modules_imported"], name
    assert value["totals"]["passed"] > 0 and not any(
        value["totals"][key] for key in ("failed", "error", "skipped")
    ), name
    assert not value["not_run"] and not value["collection_errors"], name
    target = OUT / "profiles" / name
    target.mkdir(parents=True, exist_ok=True)
    names = (
        ("native-profile.json", "pytest.xml", "pytest.log", "result.json")
        if pg
        else ("regression-native.json", "regression.xml", "regression.log")
    )
    for filename in names:
        shutil.copy2(directory / filename, target / filename)
    elapsed = sum(
        float(item.get("time", 0))
        for item in ElementTree.parse(directory / ("pytest.xml" if pg else "regression.xml")).iter(
            "testsuite"
        )
    )
    profiles[name] = dict(
        totals=value["totals"],
        platform=value["platform"],
        seconds=elapsed,
        frozen_source=True,
        vendor_modules_imported=[],
        selected=len(value["selected"]),
        deselected=value["deselected"],
        manifest=(target / names[0]).relative_to(ROOT).as_posix(),
    )
    if pg:
        runtime = read(directory / "result.json")
        assert runtime["exit_code"] == 0 and not runtime["timed_out"]
        assert runtime["stopped_after_tests"] and not runtime["database_data_retained"]
        assert runtime["test_timeout_seconds"] == 300
        assert runtime["periodic_traceback_seconds"] == 0
        rounds[name] = runtime


profile("regression", OUT)
runtime_dirs = {
    read(path)["database"]: path.parent for path in (BACKEND / ".pg-test").glob("run-*/result.json")
}
logs = {
    "browser": "browser-runner5.log",
    "production": "production-final.log",
    "security": "security-final.log",
    "publication": "publication-final.log",
    "lifecycle": "lifecycle-final.log",
    "recovery": "recovery-final.log",
    "compatibility": "compatibility-final.log",
}
for name, log in logs.items():
    database = re.search(r"fea_test_[0-9a-f]{32}", (OUT / log).read_text(encoding="utf-8"))
    assert database is not None, log
    profile(name, runtime_dirs[database.group()], pg=True)

history = {}
for log in sorted(OUT.glob("*.log")):
    if log.name in logs.values():
        continue
    database = re.search(r"fea_test_[0-9a-f]{32}", log.read_text(encoding="utf-8-sig"))
    if database is None or database.group() not in runtime_dirs:
        continue
    directory = runtime_dirs[database.group()]
    target = OUT / "profiles" / ("earlier-" + log.stem)
    target.mkdir(parents=True, exist_ok=True)
    for filename in ("native-profile.json", "pytest.xml", "pytest.log", "result.json"):
        if (directory / filename).is_file():
            shutil.copy2(directory / filename, target / filename)
    history[log.stem] = dict(
        runtime=read(directory / "result.json"),
        manifest=(target / "native-profile.json").relative_to(ROOT).as_posix(),
        included_in_final_success=False,
    )

installed = read(OUT / "installed-indexed.json")
assert installed["source_sha256"] == source and installed["installed_sources_equal"] == len(source)
assert not installed["vendor_modules_imported"]
for log in ("mypy-final-win32.log", "mypy-final-linux.log"):
    assert f"Success: no issues found in {len(source)} source files" in (OUT / log).read_text(
        encoding="utf-8"
    )
assert "All checks passed!" in (OUT / "ruff-final.log").read_text(encoding="utf-8")
assert "already formatted" in (OUT / "format-final.log").read_text(encoding="utf-8")
assert "Checked 258 actual web contract types" in (OUT / "contracts-final.log").read_text(
    encoding="utf-8"
)
frontend_log = (OUT / "frontend-final.log").read_text(encoding="utf-8")
assert re.search(r"pass 99\b", frontend_log) and re.search(r"fail 0\b", frontend_log)
assert "built in" in (OUT / "build-final.log").read_text(encoding="utf-8")
assert '"installed_sources_equal": 271' in (OUT / "installed.log").read_text(encoding="utf-8")
browser = read(OUT / "browser-building.json")
assert browser["status"] == "passed" and browser["binaryWorker"] and browser["binaryRows"] == 200
assert browser["authorizedCacheStatus"] == 304 and browser["worker_cli"]["exit_code"] == 0

legacy = {
    name: sha for name, sha in baseline["source_sha256"].items() if "/pynite_adapter/" in name
}
assert len(legacy) == 5 and all(source[name] == sha for name, sha in legacy.items())
production = {}
for kind in ("beam2d", "shell-thick", "body", "building"):
    latest = max(OUT.glob(f"production-{kind}-*.json"), key=lambda p: p.stat().st_mtime_ns)
    production[kind] = read(latest)
    assert production[kind]["measurements"]["error_code"] is None
    assert production[kind]["narrow_query"]["rows"] > 0
wheel = BACKEND / ".tools/native-completion-r08/fea_backend-0.1.0-py3-none-any.whl"
assert wheel.is_file()
records = [
    BACKEND / "Agent.md",
    BACKEND / "Architecture.md",
    BACKEND / "implementation-status.md",
    BACKEND / "docs/artifacts.md",
    BACKEND / "docs/indexed-results.md",
    BACKEND / "docs/adr/0017-indexed-npy-result-packs.md",
    ROOT / "plans/native-completion-2026-11-01/EXECUTION_STATUS.md",
    ROOT / "plans/native-completion-2026-11-01/development-log.md",
    ROOT / "plans/native-completion-2026-11-01/implementation-notes/R08.md",
]
artifacts = [
    p
    for p in OUT.rglob("*")
    if p.is_file() and p.name not in {"acceptance.json", "hash-audit.log"} and p.suffix != ".pyc"
]
receipt = dict(
    date="2026-11-05",
    step="R08",
    status="READY_FOR_REVIEW",
    scope=(
        "Windows real static indexed NPY packs, bounded binary queries "
        "and client/lifecycle foundation"
    ),
    final_profiles=profiles,
    final_rounds=rounds,
    earlier_rounds=history,
    production=production,
    storage_measurement=read(OUT / "storage-budget.json"),
    installed=installed,
    browser=dict(
        worker=browser["binaryWorker"],
        rows=browser["binaryRows"],
        cache_status=browser["authorizedCacheStatus"],
        worker_cli=browser["worker_cli"],
    ),
    frontend=dict(passed=99, failed=0, build="local profile", types=258),
    limitations=[
        "R02 remains PARTIAL; no root complete-suite/long-session reliability claim",
        (
            "Linux runtime, target S3/cloud, dynamic results "
            "and engineering-scale FE performance NOT RUN"
        ),
        "Storage repetition is not a larger FE solve; tracemalloc excludes native allocations",
        (
            "Timed thread dumps omitted only in explicit diagnostic profiles; "
            "fatal handler and all deadlines retained"
        ),
    ],
    source_sha256=source,
    lock_sha256={name: digest(ROOT / name) for name in baseline["lock_sha256"]},
    changed_backend_source_from_R07=[
        name for name, sha in source.items() if baseline["source_sha256"].get(name) != sha
    ],
    legacy_adapter_sha256=legacy,
    schema_sha256=hashes((BACKEND / "contracts").glob("*.json"), ROOT),
    frontend_source_sha256=hashes((ROOT / "frontend/src").rglob("*"), ROOT),
    frontend_build_sha256=hashes((ROOT / "frontend/dist").rglob("*"), ROOT),
    test_driver_sha256=hashes(
        [
            *(BACKEND / "tests").rglob("*.py"),
            *(BACKEND / "scripts").glob("*.py"),
            *(BACKEND / "scripts").glob("*.mjs"),
            *(ROOT / "frontend/tests").glob("*.mjs"),
        ],
        ROOT,
    ),
    artifact_sha256=hashes([*artifacts, wheel], ROOT),
    record_sha256=hashes(records, ROOT),
    next="R09; not started, no commit/push/deployment",
)
(OUT / "acceptance.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
print(
    json.dumps(dict(status=receipt["status"], profiles=profiles, application_sources=len(source)))
)
