"""Deployment configuration; secrets never enter diagnostic output."""

import os
import re
from ipaddress import ip_address
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import Field, PrivateAttr, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from fea_backend.application.agent.contracts import EgressLevel
from fea_backend.application.agent.gemini import DEFAULT_MODEL
from fea_backend.domain.jobs import QueuePolicy
from fea_backend.runtime.mode import ExecutionMode, RuntimeMode, resolve_mode


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FEA_", extra="forbid", frozen=True)

    profile: Literal["local", "local-team", "cloud"] = "local"
    runtime_mode: RuntimeMode = "auto"
    _execution_mode: ExecutionMode = PrivateAttr(default="modeling_only")
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    data_dir: Path = Path(".fea-data")
    artifact_backend: Literal["local", "s3", "supabase"] = "local"
    artifact_max_bytes: int = Field(default=268_435_456, ge=1024, le=1_073_741_824)
    artifact_s3_bucket: str | None = None
    artifact_s3_region: str | None = None
    artifact_s3_endpoint: str | None = None
    artifact_supabase_url: str | None = None
    artifact_supabase_bucket: str | None = None
    artifact_supabase_key: SecretStr | None = None
    database_url: SecretStr | None = None
    worker_database_url: SecretStr | None = None
    cloud_analysis_enabled: bool = False
    cloud_compute_profile: str = ""
    cloud_snapshot_id: str | None = None
    cloud_compensation_key: SecretStr | None = None
    queue_policy: QueuePolicy = QueuePolicy()
    identity_issuer: str | None = None
    identity_audience: str | None = None
    identity_jwks_url: str | None = None
    allowed_origins: tuple[str, ...] = (
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:8000",
        "http://localhost:8000",
    )
    allowed_hosts: tuple[str, ...] = ("127.0.0.1", "localhost", "[::1]")
    cookie_auth: bool = False
    local_token: SecretStr | None = None
    gemini_api_key: SecretStr | None = Field(default=None, validation_alias="GEMINI_API_KEY")
    gemini_model: str = Field(default=DEFAULT_MODEL, validation_alias="GEMINI_MODEL")
    agent_project_egress: dict[UUID, EgressLevel] = Field(default_factory=dict)
    worker_processes: int = Field(default=1, ge=1, le=32)
    api_max_requests: int = Field(default=64, ge=1, le=256)
    api_database_pool_size: int = Field(default=5, ge=1, le=32)
    api_database_max_overflow: int = Field(default=0, ge=0, le=16)
    api_max_streams: int = Field(default=16, ge=1, le=64)
    api_streams_per_identity: int = Field(default=4, ge=1, le=16)
    sse_poll_seconds: float = Field(default=1.0, ge=0.05, le=5, allow_inf_nan=False)
    sse_heartbeat_seconds: float = Field(default=10.0, ge=0.05, le=30, allow_inf_nan=False)
    sse_max_seconds: float = Field(default=30.0, ge=0.1, le=300, allow_inf_nan=False)
    blas_threads: int = Field(default=1, ge=1, le=32)
    max_input_bytes: int = Field(default=10_485_760, ge=1024, le=104_857_600)
    solver_allowlist: tuple[str, ...] = ()
    analysis_wall_time_seconds: float = Field(default=120.0, gt=0, le=86_400, allow_inf_nan=False)
    analysis_memory_mib: float = Field(default=2048.0, gt=0, le=1_048_576, allow_inf_nan=False)
    analysis_max_dofs: int = Field(default=50_000, ge=1, le=1_000_000)

    @property
    def http_body_limit_bytes(self) -> int:
        return 2_097_152 if self.execution_mode == "vercel" else 12_582_912

    @property
    def effective_api_max_requests(self) -> int:
        return (
            min(8, self.api_max_requests)
            if self.execution_mode == "vercel"
            else self.api_max_requests
        )

    @model_validator(mode="after")
    def check_profile(self) -> Self:
        self._execution_mode = resolve_mode(self.runtime_mode)
        if self.cloud_analysis_enabled:
            from fea_backend.workers.cloud.policy import (
                profile_allowlists,
                profile_dofs,
                profile_engines,
            )

            if (
                self.execution_mode != "vercel"
                or self.profile != "cloud"
                or not profile_engines(self.cloud_compute_profile)
                or self.solver_allowlist not in profile_allowlists(self.cloud_compute_profile)
                or self.artifact_backend != "supabase"
                or not self.cloud_snapshot_id
                or re.fullmatch(r"snap_[A-Za-z0-9]+", self.cloud_snapshot_id) is None
                or not self.worker_database_url
                or os.environ.get("VERCEL_ENV") not in {None, "production"}
                or self.analysis_wall_time_seconds > 30
                or self.analysis_memory_mib > 512
                or self.analysis_max_dofs > profile_dofs(self.cloud_compute_profile)
            ):
                raise ValueError(
                    "CONFIG_CLOUD_COST_LOCK: only a reviewed bounded free static profile is allowed"
                )
        if self.execution_mode == "vercel":
            if self.profile != "cloud":
                raise ValueError("CONFIG_VERCEL_PROFILE: Vercel requires FEA_PROFILE=cloud")
            if self.solver_allowlist and not self.cloud_analysis_enabled:
                raise ValueError(
                    "CONFIG_CLOUD_COST_LOCK: analysis requires the reviewed free profile"
                )
            if self.max_input_bytes > 1_048_576:
                raise ValueError("CONFIG_VERCEL_INPUT_LIMIT: maximum inline input is 1 MiB")
        if len(set(self.solver_allowlist)) != len(self.solver_allowlist):
            raise ValueError("CONFIG_SOLVER_ALLOWLIST: duplicate engine names are forbidden")
        if self.artifact_backend == "supabase":
            if (
                not self.artifact_supabase_url
                or not self.artifact_supabase_bucket
                or not self.artifact_supabase_key
                or self.artifact_max_bytes > 1_048_576
            ):
                raise ValueError("CONFIG_ARTIFACT: Supabase settings and 1 MiB limit required")
            from fea_backend.infrastructure.artifacts.supabase import SupabaseArtifactStore

            SupabaseArtifactStore(
                self.artifact_supabase_url,
                self.artifact_supabase_bucket,
                self.artifact_supabase_key.get_secret_value(),
                max_bytes=self.artifact_max_bytes,
            )
        if self.artifact_backend == "s3":
            if not self.artifact_s3_bucket or not self.artifact_s3_region:
                raise ValueError("CONFIG_REQUIRED: private S3 bucket and region required")
            if self.artifact_s3_endpoint:
                artifact_endpoint = urlsplit(self.artifact_s3_endpoint)
                if (
                    artifact_endpoint.username
                    or artifact_endpoint.password
                    or artifact_endpoint.query
                    or artifact_endpoint.fragment
                    or artifact_endpoint.scheme not in {"https", "http"}
                    or not artifact_endpoint.hostname
                    or artifact_endpoint.scheme == "http"
                    and artifact_endpoint.hostname not in {"127.0.0.1", "localhost", "::1"}
                ):
                    raise ValueError(
                        "CONFIG_ARTIFACT: trusted HTTPS or loopback S3 endpoint required"
                    )
        if self.artifact_backend == "s3" and urlsplit(
            self.artifact_s3_endpoint or ""
        ).hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("CONFIG_PAID_STORAGE_DISABLED: only loopback S3 is permitted")
        if self.profile == "local":
            try:
                loopback = self.host == "localhost" or ip_address(self.host).is_loopback
            except ValueError:
                loopback = False
            if not loopback:
                raise ValueError("CONFIG_LOCAL_BIND: local requires a loopback host")
        else:
            if (
                not self.database_url
                or not self.identity_issuer
                or not self.identity_audience
                or not self.identity_jwks_url
            ):
                raise ValueError("CONFIG_REQUIRED: database and identity configuration required")
            if urlsplit(self.identity_issuer).scheme != "https":
                raise ValueError("CONFIG_IDENTITY: issuer requires HTTPS")
        if self.local_token is not None:
            raise ValueError(
                "CONFIG_IDENTITY: fixed local tokens are disabled; bootstrap stored credentials"
            )
        for value in self.allowed_origins:
            origin = urlsplit(value)
            if (
                origin.scheme not in {"http", "https"}
                or not origin.hostname
                or origin.username
                or origin.path
                or origin.query
                or origin.fragment
                or "*" in value
            ):
                raise ValueError("CONFIG_ORIGIN: exact origins required")
            if self.profile != "local" and origin.scheme != "https":
                raise ValueError("CONFIG_ORIGIN: team/cloud origins require HTTPS")
        if not self.allowed_hosts or any("*" in host or "/" in host for host in self.allowed_hosts):
            raise ValueError("CONFIG_HOST: explicit hosts required")
        identity_fields = (self.identity_issuer, self.identity_audience, self.identity_jwks_url)
        if any(identity_fields):
            if not all(identity_fields):
                raise ValueError("CONFIG_IDENTITY: issuer, audience and JWKS URL required together")
            for endpoint in (self.identity_issuer, self.identity_jwks_url):
                parsed = urlsplit(endpoint or "")
                if (
                    parsed.scheme != "https"
                    or not parsed.hostname
                    or parsed.username
                    or parsed.password
                    or parsed.fragment
                ):
                    raise ValueError("CONFIG_IDENTITY: trusted HTTPS identity URLs required")
        for database_url in (self.database_url, self.worker_database_url):
            if database_url and urlsplit(database_url.get_secret_value()).scheme not in {
                "postgresql",
                "postgresql+psycopg",
            }:
                raise ValueError("CONFIG_DATABASE: PostgreSQL URL required")
        return self

    @property
    def execution_mode(self) -> ExecutionMode:
        return self._execution_mode

    @property
    def effective_solver_allowlist(self) -> tuple[str, ...]:
        return () if self.execution_mode == "modeling_only" else self.solver_allowlist

    def diagnostic(self) -> dict[str, object]:
        return {
            "profile": self.profile,
            "execution_mode": self.execution_mode,
            "host": self.host,
            "port": self.port,
            "database_configured": self.database_url is not None,
            "identity_configured": self.identity_issuer is not None,
            "worker_processes": self.worker_processes,
            "blas_threads": self.blas_threads,
        }
