"""Reuse the existing real native-worker publication/fencing/replay regressions."""

import pytest

from tests.integration.db.test_workers import jobs as jobs
from tests.integration.db.test_workers import pipeline as pipeline
from tests.integration.db.test_workers import registry as registry
from tests.integration.db.test_workers import (
    test_commit_replay_has_one_result_and_checks_worker_identity as test_commit_replay_guard,
)
from tests.integration.db.test_workers import (
    test_lost_lease_cannot_publish as test_lost_lease_guard,
)
from tests.integration.db.test_workers import (
    test_revoked_identity_after_upload_cannot_publish as test_revocation_guard,
)
from tests.integration.db.test_workers import worker as worker

__all__ = ["test_commit_replay_guard", "test_lost_lease_guard", "test_revocation_guard"]
pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]
