"""Strict installed480 requalification after exact sparse reconstruction."""

import pytest

from tests.integration.db.test_r13_scale import (
    http as http,
)
from tests.integration.db.test_r13_scale import (
    installed_runtime as installed_runtime,
)
from tests.integration.db.test_r13_scale import (
    jobs as jobs,
)
from tests.integration.db.test_r13_scale import (
    modal_store as modal_store,
)
from tests.integration.db.test_r13_scale import (
    pipeline as pipeline,
)
from tests.integration.db.test_r13_scale import (
    registry as registry,
)
from tests.integration.db.test_r13_scale import (
    test_installed_complete_sparse_scale as run_scale,
)

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize("count,scenario", [(480, "success"), (480, "cancel"), (240, "wall")])
def test_exact_reference_installed_scale(
    http, pipeline, admin_engine, monkeypatch, installed_runtime, count, scenario
):
    run_scale(http, pipeline, admin_engine, monkeypatch, installed_runtime, count, scenario)
