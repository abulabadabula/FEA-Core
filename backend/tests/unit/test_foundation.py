import json
import logging

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from fea_backend.api.app import create_app
from fea_backend.cli import main
from fea_backend.config import Settings
from fea_backend.telemetry import log_event


def test_apps_have_independent_config_and_lifecycles():
    first = create_app(Settings(port=8100))
    second = create_app(Settings(port=8200))
    with TestClient(first, base_url="http://127.0.0.1") as client:
        assert first.state.running
        assert not second.state.running
        assert client.get("/api/v1/health/live").json()["status"] == "alive"
        response = client.get("/api/v1/health/ready")
        assert response.status_code == 503
        assert response.json()["checks"]["database"] == "not_configured"
        assert first.state.settings.port == 8100
        assert second.state.settings.port == 8200
    assert not first.state.running


def test_database_configuration_does_not_imply_database_readiness():
    config = Settings(database_url="postgresql://test:DO_NOT_EXPOSE@127.0.0.1/fea")
    with TestClient(create_app(config), base_url="http://127.0.0.1") as client:
        response = client.get("/api/v1/health/ready")
        assert response.status_code == 503
        assert response.json()["checks"]["database"] == "unavailable"
        assert "DO_NOT_EXPOSE" not in response.text


@pytest.mark.parametrize(
    "values",
    [
        {"profile": "cloud"},
        {"profile": "local-team"},
        {"host": "0.0.0.0"},
        {"port": 0},
        {"blas_threads": 0},
        {"database_url": "sqlite:///example"},
    ],
)
def test_invalid_configuration(values):
    with pytest.raises(ValidationError):
        Settings(**values)


def test_doctor_never_prints_secret(monkeypatch, capsys):
    secret = "postgresql://someone:DO_NOT_PRINT@localhost/fea"
    monkeypatch.setenv("FEA_DATABASE_URL", secret)
    assert main(["doctor"]) == 0
    output = capsys.readouterr().out
    assert "DO_NOT_PRINT" not in output
    assert json.loads(output)["configuration"]["database_configured"]
    monkeypatch.setenv("FEA_DATABASE_URL", "INVALID_DO_NOT_PRINT")
    assert main(["doctor"]) == 2
    assert "DO_NOT_PRINT" not in capsys.readouterr().out


def test_logs_allow_only_context_fields(caplog):
    with caplog.at_level(logging.INFO):
        log_event(logging.getLogger("fea"), "job_failed", job_id="job:1", token="SECRET")
    assert "SECRET" not in caplog.text
    assert "job:1" in caplog.text


@pytest.mark.parametrize("command", ["serve", "worker", "scheduler", "init"])
def test_runtime_commands_require_explicit_configuration(command, capsys, monkeypatch):
    monkeypatch.delenv("FEA_DATABASE_URL", raising=False)
    monkeypatch.delenv("FEA_INIT_DATABASE_URL", raising=False)
    assert main([command]) == 2
    assert json.loads(capsys.readouterr().out)["code"] in {
        "CONFIG_DATABASE",
        "INIT_ARGUMENTS_REQUIRED",
    }
