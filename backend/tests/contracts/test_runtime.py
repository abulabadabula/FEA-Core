"""Operator boundary checks only; real service acceptance lives in test_deployment."""

import json
from threading import Event

import pytest
from alembic.script import ScriptDirectory

from fea_backend.cli import main
from fea_backend.config import Settings
from fea_backend.errors import BackendError
from fea_backend.infrastructure.backup.common import HEAD
from fea_backend.infrastructure.db.migrate import migration_config
from fea_backend.runtime.bootstrap import initialize
from fea_backend.runtime.control import _watch_stop, run_scheduler


@pytest.mark.parametrize(
    "url", ["sqlite:///x", "postgresql://a@remote.invalid/x", "postgresql://a@localhost"]
)
def test_init_requires_explicit_empty_loopback_database_without_creating_files(tmp_path, url):
    target = tmp_path / "new"
    with pytest.raises(BackendError, match="Explicit empty loopback"):
        initialize(target, url, ("native-2d",))
    assert not target.exists()


def test_init_never_overwrites_an_existing_directory(tmp_path):
    marker = tmp_path / "keep.txt"
    marker.write_text("retain user input")
    with pytest.raises(BackendError) as failure:
        initialize(tmp_path, "postgresql://unused@localhost/unused", ("native-2d",))
    assert (
        failure.value.code == "INIT_DIRECTORY_EXISTS" and marker.read_text() == "retain user input"
    )


def test_cli_initialization_errors_never_echo_operator_url(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv(
        "FEA_INIT_DATABASE_URL", "postgresql://operator:PRIVATE_TEST_PASSWORD@remote.invalid/fea"
    )
    assert main(["init", "--directory", str(tmp_path / "new")]) == 2
    value = capsys.readouterr().out
    assert "PRIVATE_TEST_PASSWORD" not in value
    assert json.loads(value)["code"] == "INIT_LOCAL_DATABASE_REQUIRED"


@pytest.mark.parametrize("seconds", [0, 31, float("nan")])
def test_scheduler_polling_rejects_unbounded_values_without_connecting(seconds):
    with pytest.raises(BackendError) as failure:
        run_scheduler(Settings(), Event(), once=True, poll_seconds=seconds)
    assert failure.value.code == "CONFIG_SCHEDULER_INTERVAL"


def test_real_migration_resources_have_current_head():
    assert (
        ScriptDirectory.from_config(migration_config()).get_current_head() == HEAD
    )


def test_doctor_reports_unavailable_requested_engine_without_running_vendor(monkeypatch, capsys):
    monkeypatch.setenv("FEA_SOLVER_ALLOWLIST", '["TEST_ONLY_MISSING_ENGINE"]')
    assert main(["doctor"]) == 2
    value = json.loads(capsys.readouterr().out)
    assert value["status"] == "not_ready" and value["code"] == "ENGINE_UNAVAILABLE"
    assert value["unavailable_engines"] == ["TEST_ONLY_MISSING_ENGINE"]
    assert value["solver_capabilities"] == [] and value["services"] == "not_checked"


def test_duplicate_allowlist_is_configuration_failure():
    with pytest.raises(ValueError, match="duplicate engine"):
        Settings(solver_allowlist=("native-2d", "native-2d"))


def test_stop_marker_rejects_stale_or_invalid_path_before_service_start(tmp_path):
    marker = tmp_path / "old.stop"
    marker.write_text("retain operator marker")
    for path, code in (
        (marker, "STOP_FILE_EXISTS"),
        (tmp_path / "missing/worker.stop", "STOP_FILE_INVALID"),
    ):
        with pytest.raises(BackendError) as caught:
            _watch_stop(path, Event())
        assert caught.value.code == code
    assert marker.read_text() == "retain operator marker"


def test_stop_marker_sets_shared_shutdown_event(tmp_path):
    stop = Event()
    marker = tmp_path / "new.stop"
    watcher = _watch_stop(marker, stop)
    try:
        marker.touch()
        assert stop.wait(2)
    finally:
        stop.set()
        watcher.join(timeout=2)
    assert not watcher.is_alive()


def test_doctor_rejects_oversubscribed_worker_threads(monkeypatch):
    from fea_backend.runtime.health import diagnostics

    monkeypatch.setattr("fea_backend.runtime.health.os.cpu_count", lambda: 1)
    report = diagnostics(Settings(worker_processes=2, blas_threads=1), check_services=False)
    assert report["status"] == "not_ready" and report["code"] == "CONFIG_WORKER_THREADS"


def test_explicit_missing_runtime_config_is_not_offline_success(tmp_path, capsys):
    assert main(["doctor", "--env-file", str(tmp_path / "missing.env")]) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "CONFIG_ENV_FILE_INVALID"
