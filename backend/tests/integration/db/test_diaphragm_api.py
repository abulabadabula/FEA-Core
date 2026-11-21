"""Real revision compilation is gated and cannot create an unverified diaphragm job."""

import json

import pytest

from fea_backend.infrastructure.db.mappings import ArtifactRow, JobRow, PlanRow
from fea_backend.infrastructure.db.result_mappings import ResultSetRow
from tests.integration.db.test_equal import count
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import registry as registry
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_native_plans import revision_bytes
from tests.integration.db.test_preprocessing import pipeline as pipeline
from tests.numerical.test_diaphragm_xy import columns

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("settlement", [False, True])
def test_real_diaphragm_compilation_does_not_create_production_plan(
    http, pipeline, admin_engine, tmp_path, enabled, settlement
):
    client, headers, _, _ = http
    source = columns()
    if settlement:
        source["supports"].append(dict(node_id="s", fixed_dofs=["UY"]))
    prefix, revision = save(http, pipeline, source)
    before = revision_bytes(admin_engine, revision)
    settings = dict(constraint_policy="diaphragm_xy_2d_offline" if enabled else "reject")
    if settlement:
        settings["prescribed_displacements"] = [dict(node_id="s", dof="UY", value=0.02)]
    endpoint = prefix + f"/revisions/{revision}"
    response = client.post(endpoint + "/compilation", headers=headers[0], json=settings)
    assert response.status_code == (200 if enabled else 422), response.text
    if enabled:
        result = response.json()
        model = result["model"]
        assert model["diaphragm_reduction"]["groups"][0]["reference_node_id"] == "r"
        assert len(model["diaphragm_reduction"]["equations"]) == 2
        assert model["plugin_provenance"][0]["kind"] == "mpc"
        assert not result["report"]["analysis_ready"] and not result["report"]["stability_checked"]
        assert any(
            d["node_id"] == "s" and d["dof"] == "UX" and d["prescribed_value"] is None
            for d in model["dof_map"]["entries"]
        )
    requested = dict(
        analysis=dict(
            kind="linear_static",
            case_ids=["c"],
            output_fields=["nodal_translation", "support_force", "member_force"],
            wall_time_seconds=60,
            memory_mib=256,
        ),
        solver=dict(allowed_engines=["native-2d"]),
        settings=dict(compiler=settings, postprocessing={}),
    )
    preview = client.post(endpoint + "/analysis-plan-preview", headers=headers[0], json=requested)
    expected = "SOLVER_CAPABILITY_UNSUPPORTED" if enabled else "PLAN_MODEL_INVALID"
    assert (
        preview.status_code == 200
        and preview.json()["plan"] is None
        and preview.json()["code"] == expected
    )
    created = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=requested),
    )
    assert created.status_code == 422 and created.json()["code"] == expected
    assert (
        client.post(endpoint + "/compilation", headers=headers[2], json=settings).status_code == 404
    )
    assert (
        client.post(
            endpoint + "/analysis-plan-preview", headers=headers[2], json=requested
        ).status_code
        == 404
    )
    assert revision_bytes(admin_engine, revision) == before
    assert all(
        count(admin_engine, table, pipeline[3][0].project_id) == 0
        for table in (ArtifactRow, JobRow, PlanRow, ResultSetRow)
    )
    (tmp_path / f"diaphragm-gate-{enabled}-{settlement}.json").write_text(
        json.dumps(
            dict(
                enabled=enabled,
                settlement=settlement,
                compilation_status=response.status_code,
                preview_code=expected,
                original_revision_unchanged=True,
                foreign_tenant_rejected=True,
                no_plan_job_artifact_result=True,
            ),
            indent=2,
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    "damage,expected",
    [("conflict", "MPC_PRESCRIBED_CONFLICT"), ("reference", "DIAPHRAGM_REFERENCE_REQUIRED")],
)
def test_real_invalid_diaphragm_keeps_revision_immutable(
    http, pipeline, admin_engine, damage, expected
):
    client, headers, _, _ = http
    source = columns()
    settings = dict(constraint_policy="diaphragm_xy_2d_offline")
    if damage == "reference":
        del source["constraints"][0]["diaphragm"]
    else:
        source["supports"] += [
            dict(node_id="r", fixed_dofs=["UX", "RZ"]),
            dict(node_id="s", fixed_dofs=["UX"]),
        ]
        settings["prescribed_displacements"] = [dict(node_id="r", dof="RZ", value=0.01)]
    prefix, revision = save(http, pipeline, source)
    before = revision_bytes(admin_engine, revision)
    result = client.post(
        prefix + f"/revisions/{revision}/compilation", headers=headers[0], json=settings
    )
    assert result.status_code == 422 and result.json()["model"] is None, result.text
    assert expected in {i["code"] for i in result.json()["report"]["issues"]}
    assert revision_bytes(admin_engine, revision) == before
