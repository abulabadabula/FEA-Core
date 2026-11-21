import json
import os
import sys
from hashlib import sha256
from pathlib import Path

import pytest

from fea_backend.native_policy import imported_vendor_modules

BACKEND = Path(__file__).resolve().parents[1]

# Historical vendor suites stay on disk and are excluded BEFORE module imports.
LEGACY_PATHS = (
    "tests/adapters/pynite",
    "tests/numerical/frame3d",
    "tests/integration/db/test_pynite_plans.py",
    "tests/numerical/postprocessing/test_shared_static.py",
    "tests/numerical/postprocessing/test_combinations_quality.py",
)
LEGACY_FUNCTIONS = {
    "test_native3d_cross_engine_common_subset",
    "test_spatial_adapter_rejects_body_and_redundant_rotation_is_not_dropped",
}
_selected = []
_excluded = []
_outcomes = {}
_collection_errors = []
_source_at_start = {}
_lock_at_start = ""


def source_hashes():
    return {
        path.relative_to(BACKEND).as_posix(): sha256(path.read_bytes()).hexdigest()
        for path in sorted((BACKEND / "src").rglob("*.py"))
    }


def pytest_sessionstart(session):
    global _source_at_start, _lock_at_start
    _source_at_start = source_hashes()
    _lock_at_start = sha256((BACKEND / "uv.lock").read_bytes()).hexdigest()


def pytest_addoption(parser):
    parser.addoption(
        "--native-only",
        action="store_true",
        default=True,
        help="Native-only policy (always enabled; legacy vendor suites retained)",
    )
    parser.addoption(
        "--native-report",
        default=".pytest_cache/native-profile.json",
        help="Machine-readable selected/excluded/outcome manifest",
    )
    parser.addoption(
        "--run-browser", action="store_true", help="Run actual built workspace acceptance"
    )
    parser.addoption(
        "--run-postgres",
        action="store_true",
        help="Run real PostgreSQL integration tests; requires FEA_TEST_ADMIN_URL",
    )


def pytest_ignore_collect(collection_path, config):
    relative = collection_path.relative_to(BACKEND).as_posix()
    if any(relative == path or relative.startswith(path + "/") for path in LEGACY_PATHS):
        return True
    if collection_path.name in {
        "test_web_workspace.py",
        "test_r03_sections_browser.py",
        "test_r04_browser.py",
        "test_r05_frames_browser.py",
        "test_r06_surfaces_browser.py",
        "test_r07_connected_browser.py",
        "test_r08_indexed_browser.py",
        "test_r09_browser.py",
        "test_r10_browser.py",
        "test_r11_modal_browser.py",
        "test_r12_modal_view_browser.py",
        "test_r12_compiled_browser.py",
        "test_r12_mass_browser.py",
        "test_r13_method_browser.py",
    }:
        return not config.getoption("--run-browser")
    if collection_path == BACKEND / "tests/integration/db":
        return not config.getoption("--run-postgres")
    return False


def pytest_report_header(config):
    platform_note = "" if os.name == "nt" else "\nWindows process acceptance NOT RUN (deselected)"
    if not config.getoption("--run-browser"):
        platform_note += "\nBuilt frontend browser acceptance NOT RUN (use --run-browser)"
    if not config.getoption("--run-postgres"):
        return (
            "PostgreSQL integration tests NOT RUN; use scripts/run_postgres_tests.py"
            + platform_note
        )
    return (
        "Native-only; real PostgreSQL integration tests enabled (no SQLite/mocks)" + platform_note
    )


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    excluded = []
    for item in items:
        reason = None
        if getattr(item, "originalname", item.name) in LEGACY_FUNCTIONS:
            reason = "historical vendor comparison/interface test; no vendor execution"
        elif hasattr(item, "callspec") and any(
            value in ("pynite", "pynite-3d")
            for value in item.callspec.params.values()
            if isinstance(value, str)
        ):
            reason = "historical vendor-only parameter; native cases retained"
        elif os.name != "nt" and item.get_closest_marker("windows_process"):
            reason = "Windows process acceptance not run on this platform"
        elif item.get_closest_marker("browser") and not config.getoption("--run-browser"):
            reason = "built frontend browser acceptance not requested"
        if reason:
            excluded.append(item)
            _excluded.append({"nodeid": item.nodeid, "reason": reason})
    if excluded:
        config.hook.pytest_deselected(items=excluded)
        items[:] = [item for item in items if item not in excluded]
    _selected.extend(item.nodeid for item in items)


def pytest_runtest_logreport(report):
    if report.failed and report.when != "call":
        _outcomes[report.nodeid] = "error"
    elif report.when == "call" and _outcomes.get(report.nodeid) != "error":
        _outcomes[report.nodeid] = report.outcome
    elif report.skipped:
        _outcomes[report.nodeid] = "skipped"


def pytest_collectreport(report):
    if report.failed:
        _collection_errors.append({"nodeid": report.nodeid, "error": str(report.longrepr)})


def pytest_sessionfinish(session, exitstatus):
    legacy_files = [
        {
            "path": path.relative_to(BACKEND).as_posix(),
            "reason": "historical vendor suite; excluded before module import",
        }
        for prefix in LEGACY_PATHS
        for path in (
            [BACKEND / prefix]
            if (BACKEND / prefix).is_file()
            else sorted((BACKEND / prefix).rglob("test_*.py"))
        )
    ]
    source_at_end = source_hashes()
    lock_at_end = sha256((BACKEND / "uv.lock").read_bytes()).hexdigest()
    frozen_source = source_at_end == _source_at_start and lock_at_end == _lock_at_start
    native_gate = not imported_vendor_modules() and frozen_source
    report = {
        "profile": "native-only",
        "platform": sys.platform,
        "exit_code": int(exitstatus) if native_gate else 1,
        "native_policy_gate_passed": native_gate,
        "vendor_modules_imported": imported_vendor_modules(),
        "legacy_files_excluded_before_import": legacy_files,
        "deselected": _excluded,
        "collection_errors": _collection_errors,
        "selected": _selected,
        "outcomes": _outcomes,
        "not_run": [node for node in _selected if node not in _outcomes],
        "totals": {
            kind: sum(value == kind for value in _outcomes.values())
            for kind in ("passed", "failed", "error", "skipped")
        },
        "optional_suites_enabled": {
            "postgres": session.config.getoption("--run-postgres"),
            "browser": session.config.getoption("--run-browser"),
        },
        "optional_suites_not_run": [
            {"suite": name, "reason": "opt-in runtime suite not requested"}
            for name, enabled in (
                ("PostgreSQL", session.config.getoption("--run-postgres")),
                ("built frontend browser", session.config.getoption("--run-browser")),
            )
            if not enabled
        ],
        "frozen_source": frozen_source,
        "source_sha256": _source_at_start,
        "source_sha256_at_end": source_at_end,
        "lock_sha256": _lock_at_start,
    }
    output = Path(session.config.getoption("--native-report"))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if imported_vendor_modules() or not frozen_source:
        session.exitstatus = 1


@pytest.fixture
def cantilever():
    return json.loads((BACKEND / "examples/canonical/cantilever.json").read_text(encoding="utf-8"))
