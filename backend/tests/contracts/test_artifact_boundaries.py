from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from fea_backend.config import Settings
from fea_backend.domain.artifacts import ArtifactDescriptor


@pytest.mark.parametrize(
    "change",
    [
        {"format": "bin", "media_type": "application/x-npz"},
        {"format": "npy", "media_type": "application/octet-stream"},
        {"state": "published", "checksum": None},
        {"revision_id": uuid4()},
    ],
)
def test_artifacts_cannot_claim_complete_or_bypass_numerical_validation(change):
    fields = dict(
        artifact_id=uuid4(),
        tenant_id=uuid4(),
        project_id=uuid4(),
        created_by=uuid4(),
        kind="diagnostic",
        format="bin",
        media_type="application/octet-stream",
        state="staged",
        byte_length=5,
        checksum="sha256:" + "0" * 64,
        created_at=datetime.now(UTC),
    )
    with pytest.raises(ValidationError):
        ArtifactDescriptor.model_validate({**fields, **change})


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://example.test",
        "https://user:secret@example.test",
        "https://example.test?token=secret",
        "file:///private/path",
    ],
)
def test_s3_configuration_does_not_accept_remote_cleartext_or_embedded_secrets(endpoint):
    with pytest.raises(ValidationError):
        Settings(
            artifact_backend="s3",
            artifact_s3_bucket="test",
            artifact_s3_region="test",
            artifact_s3_endpoint=endpoint,
        )
