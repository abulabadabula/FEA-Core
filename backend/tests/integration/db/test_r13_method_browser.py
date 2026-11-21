"""Real sparse-method UI using the current editable development Worker/SDK.

Reuses the existing bounded mass/reference acceptance; this is not an install audit.
"""

import json
import shutil
import sys
from pathlib import Path

from tests.evidence import completion_evidence
from tests.integration.db.test_r12_mass_browser import (
    http as http,
)
from tests.integration.db.test_r12_mass_browser import (
    jobs as jobs,
)
from tests.integration.db.test_r12_mass_browser import (
    modal_store as modal_store,
)
from tests.integration.db.test_r12_mass_browser import (
    pipeline as pipeline,
)
from tests.integration.db.test_r12_mass_browser import (
    pytestmark as pytestmark,
)
from tests.integration.db.test_r12_mass_browser import (
    registry as registry,
)
from tests.integration.db.test_r12_mass_browser import (
    test_r12_mass_policy_trace_and_reference_browser as run_mass_browser,
)
from tests.integration.db.test_r13_resources import installed_runtime as installed_runtime


def test_sparse_method_browser_history_plan_and_reference(
    http, pipeline, tmp_path, app_url, queue_engine, monkeypatch
):
    monkeypatch.setenv("FEA_TEST_RUNTIME_PYTHON", sys.executable)
    monkeypatch.setenv(
        "FEA_BROWSER_EXPECTED_PACKAGE",
        str(Path(__file__).resolve().parents[3] / "src/fea_backend/__init__.py"),
    )
    monkeypatch.setenv("FEA_BROWSER_MODAL_METHOD", "reciprocal_sparse_coordinate/1")
    run_mass_browser(http, pipeline, tmp_path, app_url, queue_engine, "tip")
    evidence = json.loads((tmp_path / "browser.json").read_text(encoding="utf-8"))
    assert evidence["frozen_method"] == "reciprocal_sparse_coordinate/1"
    assert evidence["method_history"] and evidence["method_invalidates_reference"]
    assert evidence["method_invalidates_plan"]
    for name in ("select", "plan", "result"):
        shutil.copy2(
            tmp_path / f"browser-method-{name}.png",
            completion_evidence("R13") / f"method-{name}.png",
        )
    evidence["runtime_scope"] = (
        "current editable development Worker/SDK; not installed qualification"
    )
    (completion_evidence("R13") / "browser-method.json").write_text(
        json.dumps(evidence, indent=2),
        encoding="utf-8",
    )


def test_sparse_verification_installed_browser(
    http, pipeline, tmp_path, app_url, queue_engine, monkeypatch, installed_runtime
):
    import os

    # Use the same audited-runtime check as the direct Worker acceptance.
    executable = installed_runtime
    assert executable == str(Path(os.environ["FEA_TEST_RUNTIME_PYTHON"]).resolve())
    monkeypatch.setenv("FEA_BROWSER_MODAL_METHOD", "reciprocal_sparse_coordinate/1")
    monkeypatch.setenv("FEA_BROWSER_MODAL_VERIFICATION", "sparse_inertia/1")
    monkeypatch.setenv("FEA_BROWSER_INSTALLED_SDK", "1")
    run_mass_browser(http, pipeline, tmp_path, app_url, queue_engine, "tip")
    evidence = json.loads((tmp_path / "browser.json").read_text(encoding="utf-8"))
    assert evidence["frozen_verification"] == "sparse_inertia/1"
    assert evidence["verification_history"]
    assert evidence["verification_invalidates_plan"]
    assert evidence["verification_invalidates_reference"]
    assert evidence["sparse_reference"]["factorizations"] > 0
    assert evidence["solver_diagnostics_match_frozen_version"]
    assert evidence["solver_diagnostics"]["version"] == "native-modal-sparse-diagnostics/1"
    assert "site-packages" in Path(evidence["sdkPackage"]).parts
    for name in (
        "method-select",
        "method-plan",
        "verification-result",
        "solver-diagnostics",
        "solver-range",
    ):
        shutil.copy2(tmp_path / f"browser-{name}.png", completion_evidence("R13") / f"{name}.png")
    evidence["runtime_scope"] = "audited noneditable installed Worker and SDK"
    (completion_evidence("R13") / "browser-verification.json").write_text(
        json.dumps(evidence, indent=2),
        encoding="utf-8",
    )
