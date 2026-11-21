import importlib.util
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[2] / "scripts/run_postgres_tests.py"
SPEC = importlib.util.spec_from_file_location("r05_pg_runner", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_exact_db_node_selection_preserves_safe_file_and_node():
    value = (
        "tests/integration/db/test_r05_frames_browser.py::"
        "test_r05_frame_ui_parameters_refresh_retry_history_and_cancel[3]"
    )
    targets, labels = MODULE.resolve_test_targets([value])
    assert targets[0].endswith(
        ".py::test_r05_frame_ui_parameters_refresh_retry_history_and_cancel[3]"
    )
    assert labels == [value]


@pytest.mark.parametrize(
    "value",
    [
        "src/fea_backend",
        "../README.md",
        "tests/integration/db::test_bad",
        "tests/integration/db/test_r05_frames_browser.py::-k",
        "tests/integration/db/test_r05_frames_browser.py::",
    ],
)
def test_db_node_selection_cannot_escape_suite_or_become_a_pytest_option(value):
    with pytest.raises(ValueError):
        MODULE.resolve_test_targets([value])
