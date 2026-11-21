"""Installed repeated-mode diagnostics survive publication and protected reads."""

import json

import pytest

from tests.evidence import completion_evidence
from tests.integration.db.test_r13_coupled_scale import (
    test_installed_coupled_scale as run_coupled_scale,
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


def test_installed_repeated_diagnostics(
    http, pipeline, admin_engine, monkeypatch, installed_runtime
):
    run_coupled_scale(
        http,
        pipeline,
        admin_engine,
        monkeypatch,
        installed_runtime,
        "repeated",
        120,
        False,
        4,
    )
    receipt = json.loads(
        (completion_evidence("R13") / "coupled-repeated.json").read_text(encoding="utf-8")
    )
    diagnostics = receipt["header"]["normalization"]["summary"]["solver_diagnostics"]
    assert (
        diagnostics["version"]
        == receipt["plan"]["execution"]["modal"]["solver_diagnostics_version"]
    )
    assert diagnostics["reduced_dofs"] == diagnostics["finite_modes"] == 240
    assert diagnostics["massless_dofs"] == 0
    assert diagnostics["requested_modes"] == diagnostics["projected_modes"] == 4
    assert diagnostics["refinement_steps"] == 1
    assert diagnostics["refinement_inverse_applications"] == 4
    assert diagnostics["inverse_applications"] == (
        diagnostics["arpack_inverse_applications"] + diagnostics["refinement_inverse_applications"]
    )
    assert diagnostics["range_iterations_xyz"][0] > 0
    assert diagnostics["range_iterations_xyz"][1:] == [0, 0]
    assert (
        diagnostics["eigenpair_elapsed_seconds"] < receipt["processes"][0]["limits"]["wall_seconds"]
    )
