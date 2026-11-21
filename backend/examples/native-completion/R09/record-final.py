"""Require real current-source R09 evidence before assembling a review receipt."""

import hashlib
import json
import re
import shutil
import sys
import zipfile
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
    count = 0
    for group in (
        "source_sha256",
        "frontend_source_sha256",
        "frontend_build_sha256",
        "schema_sha256",
        "test_driver_sha256",
        "record_sha256",
        "artifact_sha256",
        "installed_file_sha256",
        "historical_R08_artifact_sha256",
    ):
        for name, expected in receipt[group].items():
            path = BACKEND / name if group == "source_sha256" else ROOT / name
            assert digest(path) == expected, name
            count += 1
    for name, expected in receipt["lock_sha256"].items():
        assert digest(ROOT / name) == expected, name
    print(json.dumps(dict(status="verified", checked=count, historical_R08_preserved=True)))
    raise SystemExit(0)

baseline = read(OUT / "baseline.json")
source = hashes((BACKEND / "src").rglob("*.py"), BACKEND)
assert source == baseline["source_sha256"]  # R09 reuses the existing backend implementation.
frontend = hashes((ROOT / "frontend/src").rglob("*"), ROOT)
frontend_relative = {name.removeprefix("frontend/src/"): value for name, value in frontend.items()}
build = hashes((ROOT / "frontend/dist").rglob("*"), ROOT)
build_relative = {name.removeprefix("frontend/dist/"): value for name, value in build.items()}
assert all(digest(ROOT / name) == value for name, value in baseline["lock_sha256"].items())
assert all(
    digest(ROOT / name) == value
    for name, value in baseline["historical_R08_artifact_sha256"].items()
)
schemas = hashes((BACKEND / "contracts").glob("*.json"), ROOT)
assert schemas == baseline["schema_sha256"]

profiles, rounds, history = {}, {}, {}


def capture(name, directory, pg=False):
    manifest = "native-profile.json" if pg else "regression-final-native.json"
    value = read(directory / manifest)
    assert value["exit_code"] == 0 and value["native_policy_gate_passed"]
    assert value["frozen_source"] and not value["vendor_modules_imported"]
    assert value["source_sha256"] == value["source_sha256_at_end"] == source
    assert value["totals"]["passed"] and not any(
        value["totals"][key] for key in ("failed", "error", "skipped")
    )
    assert not value["collection_errors"] and not value["not_run"]
    target = OUT / "profiles" / name
    target.mkdir(parents=True, exist_ok=True)
    names = (
        ("native-profile.json", "pytest.xml", "pytest.log", "result.json")
        if pg
        else (manifest, "regression-final.xml", "regression-final.log")
    )
    for filename in names:
        shutil.copy2(directory / filename, target / filename)
    xml = directory / ("pytest.xml" if pg else "regression-final.xml")
    profiles[name] = dict(
        platform=value["platform"],
        totals=value["totals"],
        seconds=sum(
            float(item.get("time", 0)) for item in ElementTree.parse(xml).iter("testsuite")
        ),
        selected=len(value["selected"]),
        deselected=value["deselected"],
        frozen_source=True,
        vendor_modules_imported=[],
        manifest=(target / manifest).relative_to(ROOT).as_posix(),
    )
    if pg:
        runtime = read(directory / "result.json")
        assert runtime["exit_code"] == 0 and not runtime["timed_out"]
        assert runtime["test_timeout_seconds"] == 300 and runtime["periodic_traceback_seconds"] == 0
        assert runtime["stopped_after_tests"] and not runtime["database_data_retained"]
        rounds[name] = runtime


capture("regression", OUT)
directories = {
    read(path)["database"]: path.parent for path in (BACKEND / ".pg-test").glob("run-*/result.json")
}
logs = {
    f"browser-{kind}": f"browser-{kind}-runner5.log"
    for kind in ("beam2d", "building", "plane-stress")
}
logs["mesh"] = "mesh-view-runner-final.log"
for name, filename in logs.items():
    match = re.search(r"fea_test_[0-9a-f]{32}", (OUT / filename).read_text(encoding="utf-8"))
    assert match is not None, filename
    capture(name, directories[match.group()], pg=True)
for log in sorted(OUT.glob("*runner*.log")):
    if log.name in logs.values():
        continue
    match = re.search(r"fea_test_[0-9a-f]{32}", log.read_text(encoding="utf-8-sig"))
    if match is None or match.group() not in directories:
        continue
    directory = directories[match.group()]
    target = OUT / "profiles" / ("earlier-" + log.stem)
    target.mkdir(parents=True, exist_ok=True)
    for filename in ("native-profile.json", "pytest.xml", "pytest.log", "result.json"):
        if (directory / filename).is_file():
            shutil.copy2(directory / filename, target / filename)
    history[log.stem] = dict(
        runtime=read(directory / "result.json"), included_in_final_success=False
    )

browsers = {}
for kind in ("beam2d", "building", "plane-stress"):
    value = read(OUT / f"browser-{kind}-round5.json")
    assert value["status"] == "passed" and not value["external"] and not value["pageErrors"]
    for key in (
        "entityScopeRespected",
        "scaleChangesDrawingOnly",
        "cancelClearsPendingView",
        "oldJobCannotOverwriteNew",
        "modelUnchanged",
        "deletedResultHidden",
        "revokedProbeClearsView",
    ):
        assert value[key], (kind, key)
    assert value["frontend_source_sha256"] == frontend_relative
    assert value["frontend_build_sha256"] == build_relative
    assert len(value["worker_cli"]) == 2 and all(
        item["status"] == "processed" for item in value["worker_cli"]
    )
    assert all(
        item["decodedBytes"] <= 2097152 and item["rows"] <= 4000 and item["pages"] <= 32
        for item in value["measurements"]
    )
    browsers[kind] = {
        key: item
        for key, item in value.items()
        if key not in {"frontend_source_sha256", "frontend_build_sha256", "sdk", "requests"}
    }
assert browsers["beam2d"]["tableProbeCaseIsolation"] and browsers["building"]["resultWorkers"] > 0
assert (
    browsers["building"]["topBottomMatchSDK"]
    and browsers["plane-stress"]["unsmoothedSurfaceSamples"]
)
mesh = read(OUT / "mesh-view.json")
assert mesh["station_sides"] == ["left", "right"] and mesh["fe_subsegments"] == 4
assert mesh["max_abs_force_error"] < 2e-8 and mesh["quality"] == "passed"

installed = read(OUT / "installed-final.log")
assert installed["installed_sources_equal"] == len(source) == 271
assert installed["http_paths"] == 47 and not installed["vendor_modules_imported"]
wheel = BACKEND / ".tools/native-completion-r09/fea_backend-0.1.0-py3-none-any.whl"
installed_root = BACKEND / ".venv-native/Lib/site-packages/fea_backend"
with zipfile.ZipFile(wheel) as package:
    for name, expected in source.items():
        relative = name.removeprefix("src/fea_backend/")
        assert hashlib.sha256(package.read("fea_backend/" + relative)).hexdigest() == expected
        assert digest(installed_root / relative) == expected
    for path in (BACKEND / "migrations").rglob("*.py"):
        name = path.relative_to(BACKEND / "migrations").as_posix()
        assert hashlib.sha256(
            package.read("fea_backend/_migrations/" + name)
        ).hexdigest() == digest(path)
for log in ("mypy-final-win32.log", "mypy-final-linux.log"):
    assert "Success: no issues found in 271 source files" in (OUT / log).read_text(encoding="utf-8")
assert "All checks passed!" in (OUT / "ruff-final.log").read_text(encoding="utf-8")
assert "already formatted" in (OUT / "format-final.log").read_text(encoding="utf-8")
assert "Checked 258 actual web contract types" in (OUT / "contracts-final.log").read_text(
    encoding="utf-8"
)
assert re.search(r"pass 112\b", (OUT / "frontend-final.log").read_text(encoding="utf-8"))
assert re.search(r"fail 0\b", (OUT / "frontend-final.log").read_text(encoding="utf-8"))
assert "built in" in (OUT / "build-final.log").read_text(encoding="utf-8")
records = [
    BACKEND / "Agent.md",
    BACKEND / "Architecture.md",
    BACKEND / "implementation-status.md",
    BACKEND / "docs/static-result-viewer.md",
    ROOT / "plans/native-completion-2026-11-01/EXECUTION_STATUS.md",
    ROOT / "plans/native-completion-2026-11-01/development-log.md",
    ROOT / "plans/native-completion-2026-11-01/implementation-notes/R09.md",
]
artifacts = [
    path
    for path in OUT.rglob("*")
    if path.is_file()
    and path.name not in {"acceptance.json", "hash-audit.log"}
    and path.suffix != ".pyc"
]
receipt = dict(
    date="2026-11-05",
    step="R09",
    status="READY_FOR_REVIEW",
    scope=(
        "Frozen native static sample viewer, exact probes and bounded loading "
        "in existing Windows 2D/3D workspaces"
    ),
    final_profiles=profiles,
    final_rounds=rounds,
    earlier_rounds=history,
    browsers=browsers,
    mesh=mesh,
    installed=installed,
    frontend=dict(passed=112, failed=0, types=258, build="local"),
    preexisting_backend_changes_since_R08=baseline["preexisting_backend_changes_since_R08"],
    preexisting_frontend_changes_since_R08=baseline["preexisting_frontend_changes_since_R08"],
    backend_application_changes_in_R09=[],
    changed_frontend_source_from_R09_start=[
        name
        for name, value in frontend.items()
        if baseline["frontend_source_sha256"].get(name) != value
    ],
    limitations=[
        "R02 remains PARTIAL; no root-suite, long-session or concurrent-release claim",
        (
            "Linux runtime, target cloud, engineering-scale FE performance, "
            "filled/smoothed contours and dynamic views NOT RUN"
        ),
        (
            "Deformation/member lines join returned samples; no new continuous recovery "
            "or reconstructed deformed surface mesh"
        ),
        (
            "Existing frontend regression/model roundtrip checked; "
            "no separate full PDF browser session"
        ),
    ],
    source_sha256=source,
    lock_sha256=baseline["lock_sha256"],
    schema_sha256=schemas,
    historical_R08_artifact_sha256=baseline["historical_R08_artifact_sha256"],
    frontend_source_sha256=frontend,
    frontend_build_sha256=build,
    installed_file_sha256=hashes(
        [installed_root / name.removeprefix("src/fea_backend/") for name in source], ROOT
    ),
    test_driver_sha256=hashes(
        [
            *(BACKEND / "tests").rglob("*.py"),
            *(BACKEND / "scripts").glob("*.py"),
            *(BACKEND / "scripts").glob("*.mjs"),
            *(ROOT / "frontend/tests").glob("*.mjs"),
        ],
        ROOT,
    ),
    record_sha256=hashes(records, ROOT),
    artifact_sha256=hashes([*artifacts, wheel], ROOT),
    next="R10 selected compatible-mesh scope; not started; no commit/push/deployment",
)
(OUT / "acceptance.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
print(
    json.dumps(
        dict(
            status=receipt["status"],
            profiles=profiles,
            source_files=len(source),
            frontend_passed=112,
            historical_R08_files=len(baseline["historical_R08_artifact_sha256"]),
        )
    )
)
