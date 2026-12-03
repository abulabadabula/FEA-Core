"""Execution selection and real ASGI boundaries without external credentials."""

import importlib.util
import traceback
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fea_backend.config import Settings
from fea_backend.runtime.mode import resolve_mode


@pytest.mark.parametrize(
    ("host", "env", "expected"),
    [
        ("nt", {}, "windows_worker"),
        ("posix", {}, "modeling_only"),
        ("nt", {"VERCEL": "1", "VERCEL_ENV": "preview"}, "vercel"),
        ("posix", {"VERCEL": "1", "VERCEL_ENV": "production"}, "vercel"),
        ("posix", {"VERCEL_ENV": "production"}, "modeling_only"),
        ("nt", {"VERCEL": "1", "VERCEL_ENV": "development"}, "modeling_only"),
        ("nt", {"VERCEL": "1"}, "modeling_only"),
        ("posix", {"VERCEL": "0", "VERCEL_ENV": "preview"}, "modeling_only"),
    ],
)
def test_auto_mode(host, env, expected):
    assert resolve_mode(environment=env, platform=host) == expected


def test_explicit_mode_precedes_detection():
    env = {"VERCEL": "1", "VERCEL_ENV": "production"}
    assert resolve_mode("modeling_only", environment=env, platform="nt") == "modeling_only"
    assert resolve_mode("vercel", environment={}, platform="posix") == "vercel"
    with pytest.raises(ValueError, match="native Windows"):
        resolve_mode("windows_worker", environment={}, platform="posix")


def cloud_settings(**overrides):
    values = {
        "runtime_mode": "vercel",
        "profile": "cloud",
        "database_url": "postgresql://restricted:TEST_ONLY@localhost/unused",
        "identity_issuer": "https://identity.invalid/auth/v1",
        "identity_audience": "authenticated",
        "identity_jwks_url": "https://identity.invalid/auth/v1/.well-known/jwks.json",
        "allowed_hosts": ("backend.invalid",),
        "allowed_origins": ("https://frontend.invalid",),
        "max_input_bytes": 1_048_576,
    }
    return Settings(**(values | overrides))


def test_cloud_requires_identity_profile_and_bounded_input():
    with pytest.raises(ValueError, match="FEA_PROFILE=cloud"):
        cloud_settings(profile="local")
    with pytest.raises(ValueError, match="maximum inline input"):
        cloud_settings(max_input_bytes=1_048_577)
    with pytest.raises(ValueError, match="CONFIG_CLOUD_COST_LOCK"):
        cloud_settings(solver_allowlist=("native-2d",))
    config = cloud_settings()
    assert config.diagnostic()["execution_mode"] == "vercel"
    assert "TEST_ONLY" not in str(config.diagnostic())


def test_modeling_only_does_not_advertise_configured_solvers():
    config = Settings(runtime_mode="modeling_only", solver_allowlist=("native-2d",))
    assert config.effective_solver_allowlist == ()


def test_cloud_cannot_store_durable_results_in_temporary_local_files():
    from fea_backend.errors import BackendError
    from fea_backend.infrastructure.artifacts.factory import artifact_store

    with pytest.raises(BackendError, match="private remote"):
        artifact_store(cloud_settings())


def test_supabase_storage_configuration_is_bounded_and_secret_safe():
    config = cloud_settings(
        artifact_backend="supabase",
        artifact_supabase_url="https://storage.invalid",
        artifact_supabase_bucket="private",
        artifact_supabase_key="TEST_ONLY_STORAGE_SECRET",
        artifact_max_bytes=1_048_576,
    )
    assert "TEST_ONLY_STORAGE_SECRET" not in str(config.diagnostic())
    assert "TEST_ONLY_STORAGE_SECRET" not in repr(config)
    with pytest.raises(ValueError, match="1 MiB"):
        cloud_settings(
            artifact_backend="supabase",
            artifact_supabase_url="https://storage.invalid",
            artifact_supabase_bucket="private",
            artifact_supabase_key="TEST_ONLY_STORAGE_SECRET",
            artifact_max_bytes=1_048_577,
        )


def test_vercel_startup_validation_does_not_log_raw_secret_input(monkeypatch):
    def invalid_app():
        return cloud_settings(
            artifact_supabase_key="TEST_ONLY_STORAGE_SECRET", max_input_bytes=2_000_000
        )

    monkeypatch.setattr("fea_backend.api.app.create_app", invalid_app)
    spec = importlib.util.spec_from_file_location(
        "fea_vercel_invalid_entry_test", Path(__file__).resolve().parents[2] / "main.py"
    )
    module = importlib.util.module_from_spec(spec)
    with pytest.raises(RuntimeError, match="CONFIG_INVALID") as error:
        spec.loader.exec_module(module)
    rendered = "".join(traceback.format_exception(error.value))
    assert "TEST_ONLY_STORAGE_SECRET" not in rendered


def test_vercel_entry_liveness_auth_hosts_and_preflight(monkeypatch):
    config = cloud_settings()
    # Construct the real application without connecting to the placeholder database.
    from fea_backend.api.app import create_app

    monkeypatch.setattr("fea_backend.api.app.create_app", lambda: create_app(config))
    spec = importlib.util.spec_from_file_location(
        "fea_vercel_entry_test", Path(__file__).resolve().parents[2] / "main.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with TestClient(module.app, base_url="https://backend.invalid") as client:
        assert client.get("/api/v1/health/live").json()["status"] == "alive"
        assert client.get("/api/v1/auth/me").status_code == 401
        assert (
            client.get("/api/v1/health/live", headers={"Host": "other.invalid"}).status_code == 400
        )
        response = client.options(
            "/api/v1/auth/me",
            headers={
                "Origin": "https://frontend.invalid",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "Authorization",
            },
        )
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == "https://frontend.invalid"
        assert response.headers["access-control-max-age"] == "3600"
        rejected = client.options(
            "/api/v1/auth/me",
            headers={"Origin": "https://untrusted.invalid", "Access-Control-Request-Method": "GET"},
        )
        assert rejected.status_code == 400


def free_compute_settings(**overrides):
    return cloud_settings(
        **(
            {
                "cloud_analysis_enabled": True,
                "cloud_compute_profile": "native2d-free-v1",
                "solver_allowlist": ("native-2d",),
                "cloud_snapshot_id": "snap_localonly",
                "worker_database_url": "postgresql://worker:TEST_ONLY@localhost/unused",
                "artifact_backend": "supabase",
                "artifact_supabase_url": "https://storage.invalid",
                "artifact_supabase_bucket": "fea-core-artifacts",
                "artifact_supabase_key": "TEST_ONLY",
                "artifact_max_bytes": 1048576,
                "analysis_wall_time_seconds": 30,
                "analysis_memory_mib": 512,
                "analysis_max_dofs": 300,
            }
            | overrides
        )
    )


def test_cloud_profile_is_explicit_production_only_and_bounded(monkeypatch):
    from fea_backend.workers.cloud.policy import require_cloud_execution

    monkeypatch.setenv("VERCEL_ENV", "production")
    require_cloud_execution(free_compute_settings())
    for mutation in (
        {"cloud_compute_profile": ""},
        {"solver_allowlist": ("native-3d",)},
        {"analysis_wall_time_seconds": 31},
        {"analysis_max_dofs": 301},
        {"analysis_memory_mib": 513},
        {"artifact_backend": "local"},
    ):
        with pytest.raises(ValueError, match="CONFIG_CLOUD_COST_LOCK"):
            free_compute_settings(**mutation)
    monkeypatch.setenv("VERCEL_ENV", "preview")
    with pytest.raises(ValueError, match="CONFIG_CLOUD_COST_LOCK"):
        free_compute_settings()
