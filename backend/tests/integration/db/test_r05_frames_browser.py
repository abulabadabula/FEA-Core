import shutil

import pytest

from tests.evidence import completion_evidence
from tests.integration.db import test_web_workspace as workspace
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_http_jobs import registry as registry

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process, pytest.mark.browser]


@pytest.mark.parametrize("dimension", [2, 3])
def test_r05_frame_ui_parameters_refresh_retry_history_and_cancel(
    http, pipeline, tmp_path, dimension
):
    workspace.test_actual_workspace_refresh_edit_sdk_api_equivalence(
        http, pipeline, tmp_path, dimension, frame_case=True
    )
    out = completion_evidence("R05")
    for extension in ("json", "png"):
        shutil.copy2(tmp_path / f"browser.{extension}", out / f"browser-{dimension}d.{extension}")
