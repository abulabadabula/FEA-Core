"""Opt-in complete sparse quality through a real audited installed Worker."""

import pytest

from tests.integration.db import test_r13_resources as resources
from tests.integration.db.test_r13_resources import (
    http as http,
)
from tests.integration.db.test_r13_resources import (
    installed_runtime as installed_runtime,
)
from tests.integration.db.test_r13_resources import (
    jobs as jobs,
)
from tests.integration.db.test_r13_resources import (
    modal_store as modal_store,
)
from tests.integration.db.test_r13_resources import (
    pipeline as pipeline,
)
from tests.integration.db.test_r13_resources import (
    registry as registry,
)

pytestmark = resources.pytestmark


@pytest.mark.parametrize("fault", ["success", "cancel", "output"])
def test_installed_sparse_verification(
    http, pipeline, admin_engine, monkeypatch, installed_runtime, fault
):
    monkeypatch.setattr(resources, "COUNT", 64)
    resources.test_installed_sparse_worker_resources(
        http,
        pipeline,
        admin_engine,
        monkeypatch,
        installed_runtime,
        fault,
        verification="sparse_inertia/1",
        cancellation_phase="postprocessing",
    )
