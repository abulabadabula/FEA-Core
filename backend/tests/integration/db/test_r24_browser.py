"""Actual built UI reads an isolated restored database and observes real deletion."""

import os
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from fea_backend.api.app import create_app
from tests.evidence import completion_evidence
from tests.integration.db.test_r24_recovery import (
    test_reference_inventory_roundtrip_exports_blocks_and_pending_authority as roundtrip,
)
from tests.integration.db.test_web_workspace import TestOnlySPA

pytestmark = [
    pytest.mark.postgres,
    pytest.mark.windows_process,
    pytest.mark.browser,
    pytest.mark.usefixtures("queue_engine"),
]
BACKEND = Path(__file__).resolve().parents[3]


def observe_restored(settings, original, fresh, prefix, job_id, result_base):
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(32)
    origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
    app = create_app(settings.model_copy(update={"allowed_origins": (origin,)}))
    app.mount("/", TestOnlySPA(directory=BACKEND.parent / "frontend/dist", html=True))
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=0,
            http="h11",
            ws="none",
            log_config=None,
            access_log=False,
            timeout_graceful_shutdown=1,
        )
    )
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    out = completion_evidence("R24")
    try:
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started
        result = subprocess.run(
            ["node", str(BACKEND / "scripts/browser_recovery_acceptance.mjs")],
            env={
                **os.environ,
                "FEA_BROWSER_ORIGIN": origin,
                "FEA_BROWSER_TENANT": fresh["tenant_id"],
                "FEA_BROWSER_PROJECT": prefix.rsplit("/", 1)[1],
                "FEA_BROWSER_TOKEN": fresh["token"],
                "FEA_BROWSER_OLD_TOKEN": original["token"],
                "FEA_BROWSER_JOB": job_id,
                "FEA_BROWSER_RESULT_BASE": result_base,
                "FEA_BROWSER_RECEIPT": str(out / "restored-browser.json"),
                "FEA_BROWSER_SCREENSHOT": str(out / "restored-browser.png"),
                "FEA_BROWSER_DELETED_SCREENSHOT": str(out / "deleted-browser.png"),
            },
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=180,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        assert result.returncode == 0, result.stderr
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        listener.close()
        assert not thread.is_alive()


def test_built_ui_restores_history_and_hides_tombstoned_result(admin_url, tmp_path, cantilever):
    roundtrip(admin_url, tmp_path, cantilever, "3d", browser_observer=observe_restored)
