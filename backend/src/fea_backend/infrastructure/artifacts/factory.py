"""Explicit configured store only; no remote probing or credential lookup at module import."""

from urllib.parse import urlsplit

from fea_backend.application.ports.artifacts import ArtifactStore
from fea_backend.config import Settings
from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.local import LocalArtifactStore
from fea_backend.infrastructure.db.free_tier import FreeTierGuard


def artifact_store(
    settings: Settings, *, resource_guard: FreeTierGuard | None = None
) -> ArtifactStore:
    if settings.artifact_backend == "local":
        if settings.execution_mode == "vercel":
            raise BackendError(
                "ARTIFACT_BACKEND_UNAVAILABLE",
                "Vercel requires verified private remote artifact storage",
            )
        return LocalArtifactStore(
            settings.data_dir / "artifacts", max_bytes=settings.artifact_max_bytes
        )
    if settings.artifact_backend == "supabase":
        from fea_backend.infrastructure.artifacts.supabase import SupabaseArtifactStore

        assert settings.artifact_supabase_url is not None
        assert settings.artifact_supabase_bucket is not None
        assert settings.artifact_supabase_key is not None
        if settings.execution_mode == "vercel" and resource_guard is None:
            raise BackendError("FREE_TIER_GUARD_UNAVAILABLE", "Private storage admission required")
        if settings.execution_mode == "vercel":
            host = urlsplit(settings.artifact_supabase_url).hostname or ""
            issuer_host = urlsplit(settings.identity_issuer or "").hostname
            if (
                not host.endswith(".supabase.co")
                or host != issuer_host
                or settings.artifact_supabase_bucket != "fea-core-artifacts"
            ):
                raise BackendError(
                    "CONFIG_PAID_STORAGE_DISABLED",
                    "Only the dedicated Supabase project/bucket is allowed",
                )
        return SupabaseArtifactStore(
            settings.artifact_supabase_url,
            settings.artifact_supabase_bucket,
            settings.artifact_supabase_key.get_secret_value(),
            max_bytes=settings.artifact_max_bytes,
            admit=resource_guard.storage if resource_guard is not None else None,
        )
    try:
        import boto3
        from botocore.config import Config
    except ImportError as exc:
        raise BackendError(
            "ARTIFACT_BACKEND_UNAVAILABLE", "Configured S3 storage requires its optional SDK"
        ) from exc

    from fea_backend.infrastructure.artifacts.s3 import S3ArtifactStore

    assert settings.artifact_s3_bucket is not None and settings.artifact_s3_region is not None
    try:
        client = boto3.client(
            "s3",
            region_name=settings.artifact_s3_region,
            endpoint_url=settings.artifact_s3_endpoint,
            config=Config(
                signature_version="s3v4",
                connect_timeout=5,
                read_timeout=30,
                retries={"mode": "standard", "max_attempts": 2},
            ),
        )
    except Exception as exc:
        raise BackendError(
            "ARTIFACT_BACKEND_UNAVAILABLE", "Configured private S3 backend cannot initialize"
        ) from exc
    return S3ArtifactStore(
        client,
        settings.artifact_s3_bucket,
        namespace=settings.artifact_s3_region + "\0" + (settings.artifact_s3_endpoint or "aws"),
        max_bytes=settings.artifact_max_bytes,
    )
