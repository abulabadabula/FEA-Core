import shutil

import pytest

from fea_backend.solvers.registry import production_registry
from tests.integration.db import test_web_workspace as workspace
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process, pytest.mark.browser]


@pytest.fixture(scope="session")
def registry():
    return production_registry(("native-2d", "native-plane-2d"))


def test_r04_area_capabilities_locate_edit_replan_and_real_job(http, pipeline, tmp_path):
    workspace.test_actual_workspace_refresh_edit_sdk_api_equivalence(
        http, pipeline, tmp_path, 2, contract_case=True
    )
    from tests.evidence import completion_evidence

    out = completion_evidence("R04")
    shutil.copy2(tmp_path / "browser.json", out / "browser.json")
    shutil.copy2(tmp_path / "browser.png", out / "browser.png")
