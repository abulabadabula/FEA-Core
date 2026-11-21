"""Real filesystem checks for owned, stopped test database retention boundaries."""

import copy
import os
import runpy
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/run_postgres_tests.py"


@pytest.fixture
def owned_cluster(tmp_path):
    scope = runpy.run_path(str(SCRIPT))
    cleanup = scope["discard_successful_database"]
    cleanup.__globals__["ROOT"] = tmp_path
    run = tmp_path / ".pg-test" / ("run-" + uuid4().hex)
    data = run / "data"
    (data / "global").mkdir(parents=True)
    (data / "PG_VERSION").write_text("17", encoding="utf-8")
    (data / "global/pg_control").write_bytes(b"Synthetic control marker")
    (run / "result.json").write_text('{"saved":true}', encoding="utf-8")
    (run / "pytest.xml").write_text("<testsuites/>", encoding="utf-8")
    evidence = dict(
        exit_code=0,
        timed_out=False,
        stopped_after_tests=True,
        test_totals=dict(tests=1, failures=0, errors=0, skipped=0),
    )
    return cleanup, run, data, evidence


def test_only_owned_successful_data_removed_receipts_and_other_runs_preserved(owned_cluster):
    cleanup, run, data, evidence = owned_cluster
    other = run.parent / ("run-" + uuid4().hex) / "data"
    other.mkdir(parents=True)
    sentinel = other / "keep.txt"
    sentinel.write_text("untouched", encoding="utf-8")
    assert cleanup(run, data, evidence, keep=False) == "removed_after_success"
    assert not data.exists()
    assert (run / "result.json").read_text("utf-8") == '{"saved":true}'
    assert (run / "pytest.xml").is_file()
    assert sentinel.read_text("utf-8") == "untouched"


@pytest.mark.parametrize(
    "change",
    ["keep", "failed", "timeout", "not-stopped", "zero-tests", "skipped", "missing-totals"],
)
def test_failed_incomplete_and_requested_diagnostics_are_retained(owned_cluster, change):
    cleanup, run, data, original = owned_cluster
    evidence = copy.deepcopy(original)
    if change == "failed":
        evidence["exit_code"] = 1
    elif change == "timeout":
        evidence["timed_out"] = True
    elif change == "not-stopped":
        evidence["stopped_after_tests"] = False
    elif change == "zero-tests":
        evidence["test_totals"]["tests"] = 0
    elif change == "skipped":
        evidence["test_totals"]["skipped"] = 1
    elif change == "missing-totals":
        evidence.pop("test_totals")
    outcome = cleanup(run, data, evidence, keep=change == "keep")
    assert outcome in {"kept_by_request", "retained_failed_or_incomplete"}
    assert (data / "global/pg_control").is_file()


@pytest.mark.parametrize(
    "change", ["live", "missing-version", "missing-control", "wrong-run", "wrong-data"]
)
def test_live_and_unverified_targets_never_deleted(owned_cluster, change):
    cleanup, run, data, evidence = owned_cluster
    if change == "live":
        (data / "postmaster.pid").write_text("123", encoding="utf-8")
    elif change == "missing-version":
        (data / "PG_VERSION").unlink()
    elif change == "missing-control":
        (data / "global/pg_control").unlink()
    elif change == "wrong-run":
        run = run.parent / "not-a-run"
    elif change == "wrong-data":
        data = run
    assert cleanup(run, data, evidence, keep=False) == "retained_unsafe_path_or_live_cluster"
    assert data.exists()


def test_nested_junction_or_symlink_cannot_escape_owned_cluster(owned_cluster, tmp_path):
    cleanup, run, data, evidence = owned_cluster
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "keep.txt"
    sentinel.write_text("untouched", encoding="utf-8")
    link = data / "foreign-directory"
    if os.name == "nt":
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(outside)], check=True, capture_output=True
        )
    else:
        link.symlink_to(outside, target_is_directory=True)
    try:
        assert cleanup(run, data, evidence, keep=False) == "retained_unsafe_path_or_live_cluster"
        assert sentinel.read_text("utf-8") == "untouched"
        assert data.is_dir()
    finally:
        if os.name == "nt":
            link.rmdir()
        else:
            link.unlink()
