"""Browser opt-in is enforced for newer marked modules, before fixtures execute."""

import json
import subprocess
import sys

import pytest


@pytest.mark.parametrize("enabled", [False, True])
def test_marked_browser_collection_requires_explicit_opt_in(tmp_path, enabled):
    report = tmp_path / "selection.json"
    command = [
        sys.executable,
        "-m",
        "pytest",
        "--collect-only",
        "-q",
        "--run-postgres",
        "tests/integration/db/test_r22_browser.py",
        "--native-report=" + str(report),
    ]
    if enabled:
        command.append("--run-browser")
    result = subprocess.run(command, capture_output=True, timeout=60)
    assert result.returncode == (0 if enabled else 5), result.stderr.decode(errors="replace")
    value = json.loads(report.read_text())
    assert len(value["selected"]) == (1 if enabled else 0)
    assert value["vendor_modules_imported"] == []
    if not enabled:
        assert value["deselected"][0]["reason"] == "built frontend browser acceptance not requested"
