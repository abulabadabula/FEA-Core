"""Reuse the real building workflow and add actual binary Worker/cache assertions."""

import pytest

from tests.integration.db.test_r07_connected_browser import (
    http as http,
)
from tests.integration.db.test_r07_connected_browser import (
    jobs as jobs,
)
from tests.integration.db.test_r07_connected_browser import (
    pipeline as pipeline,
)
from tests.integration.db.test_r07_connected_browser import (
    registry as registry,
)
from tests.integration.db.test_r07_connected_browser import (
    test_r07_real_connected_building_ui_and_frozen_result as run_connected,
)

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process, pytest.mark.browser]


def test_r08_built_binary_worker_and_authorized_cache(
    http, pipeline, tmp_path, app_url, queue_engine, monkeypatch
):
    monkeypatch.setenv("FEA_BROWSER_R08", "1")
    run_connected(http, pipeline, tmp_path, app_url, queue_engine, "building")
