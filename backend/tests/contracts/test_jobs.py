from uuid import uuid4

import pytest
from pydantic import ValidationError

from fea_backend.config import Settings
from fea_backend.domain.jobs import JobOptions, LeaseToken, QueuePolicy


@pytest.mark.parametrize("value", [0, 4, True, 1.5, "2"])
def test_client_attempts_are_strict_and_bounded(value):
    with pytest.raises(ValidationError):
        JobOptions(max_attempts=value)


@pytest.mark.parametrize(
    "fields",
    [
        {"lease_seconds": 0},
        {"lease_seconds": 301},
        {"tenant_concurrency": 0},
        {"project_memory_mib": -1},
        {"tenant_budget_ms": True},
        {"aging_seconds": 0},
    ],
)
def test_server_queue_policy_limits_are_explicit(fields):
    with pytest.raises(ValidationError):
        QueuePolicy.model_validate(fields)


def test_worker_database_secret_is_validated_and_excluded_from_diagnostics():
    config = Settings(worker_database_url="postgresql://worker:TEST_ONLY_SECRET@127.0.0.1/fea")
    assert "TEST_ONLY_SECRET" not in str(config.diagnostic())
    with pytest.raises(ValidationError):
        Settings(worker_database_url="sqlite:///not-a-durable-queue")


def test_ownership_token_cannot_use_zero_or_boolean_fence():
    ids = {
        name: uuid4() for name in ("tenant_id", "project_id", "job_id", "attempt_id", "worker_id")
    }
    for value in (0, True):
        with pytest.raises(ValidationError):
            LeaseToken(**ids, fencing_token=value)


def test_client_options_cannot_inject_tenant_budget_or_worker_identity():
    for extra in ({"tenant_budget_ms": 1}, {"worker_id": str(uuid4())}):
        with pytest.raises(ValidationError):
            JobOptions.model_validate(extra)
