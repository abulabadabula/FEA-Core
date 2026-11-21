"""Installed sparse inertia qualification retains massless-rotation admission refusal."""

import pytest

from tests.integration.db.test_r13_bending import (
    test_installed_bending_rotation_and_refusal as run_bending,
)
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

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize("count", [8, 16, 32, 64])
def test_installed_sparse_bending_inertia(
    http, pipeline, admin_engine, monkeypatch, installed_runtime, count
):
    run_bending(
        http,
        pipeline,
        admin_engine,
        monkeypatch,
        installed_runtime,
        count,
        "sparse_inertia/1",
        "SPARSE_MODAL_RESIDUAL" if count == 64 else None,
    )
