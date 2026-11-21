"""Actual published boundary mesh rows consumed by the current TypeScript diagram builder."""

import json
import os
import subprocess

import pytest

from tests.integration.db.test_mesh_plans import (
    http as http,
)
from tests.integration.db.test_mesh_plans import (
    jobs as jobs,
)
from tests.integration.db.test_mesh_plans import (
    pipeline as pipeline,
)
from tests.integration.db.test_mesh_plans import (
    registry as registry,
)
from tests.integration.db.test_mesh_plans import (
    test_boundary_mesh_installed_worker_original_member_queries as run_boundary,
)
from tests.r07_cases import BACKEND

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def test_r09_real_mesh_discontinuity_and_source_fe_diagram_mapping(
    http, pipeline, admin_engine, tmp_path
):
    run_boundary(http, pipeline, admin_engine, tmp_path, "frame2d", "plane4")
    observed = json.loads(
        (tmp_path / "boundary-observed-frame2d-plane4.json").read_text(encoding="utf-8")
    )
    prefix = f"/api/v1/projects/{pipeline[3][0].project_id}"
    response = http[0].get(
        prefix + f"/revisions/{observed['plan']['revision_id']}", headers=http[1][0]
    )
    assert response.status_code == 200
    payload = tmp_path / "view-input.json"
    payload.write_text(
        json.dumps(dict(model=response.json()["canonical_model"], rows=observed["fields"])),
        encoding="utf-8",
    )
    process = subprocess.run(
        [
            "node",
            "--experimental-strip-types",
            str(BACKEND / "scripts/r09_mesh_viewer_bridge.mjs"),
            str(payload),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    assert process.returncode == 0, process.stdout + process.stderr
    evidence = json.loads(process.stdout)
    assert evidence["station_sides"] == ["left", "right"] and evidence["source_entity"] == "member"
    evidence.update(
        job_id=observed["job_id"],
        quality=observed["quality"],
        measurements=observed["measurements"],
        frozen_plan=observed["plan"],
    )
    from tests.evidence import completion_evidence

    (completion_evidence("R09") / "mesh-view.json").write_text(
        json.dumps(evidence, indent=2) + "\n", encoding="utf-8"
    )
