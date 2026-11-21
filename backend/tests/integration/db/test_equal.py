"""Real Equal compilation cannot open an unverified production execution path."""

import json

import pytest
from sqlalchemy import func, select

from fea_backend.domain.contracts import PlanPreview
from fea_backend.infrastructure.db.mappings import ArtifactRow, JobRow, PlanRow
from fea_backend.infrastructure.db.result_mappings import ResultSetRow
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import registry as registry
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_native_plans import revision_bytes
from tests.integration.db.test_preprocessing import pipeline as pipeline
from tests.numerical.equal.test_equal import bars

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def count(engine, table, project):
    with engine.connect() as connection:
        return connection.scalar(
            select(func.count()).select_from(table).where(table.project_id == project)
        )


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("settlement", [False, True])
def test_equal_compilation_is_explicit_and_no_production_plan_job_or_result_is_created(
    http, pipeline, admin_engine, tmp_path, enabled, settlement
):
    client, headers, _, _ = http
    prefix, revision = save(http, pipeline, bars())
    project = pipeline[3][0].project_id
    before = revision_bytes(admin_engine, revision)
    settings = dict(constraint_policy="equal_2d_offline" if enabled else "reject")
    if settlement:
        settings["prescribed_displacements"] = [dict(node_id="a0", dof="UX", value=0.2)]
    endpoint = prefix + f"/revisions/{revision}"
    compiled = client.post(endpoint + "/compilation", headers=headers[0], json=settings)
    assert compiled.status_code == (200 if enabled else 422), compiled.text
    data = compiled.json()
    if enabled:
        reduction = data["model"]["equal_reduction"]
        assert len(reduction["equations"]) == 1 and len(reduction["representatives"]) == 1
        assert data["model"]["plugin_provenance"][0]["kind"] == "mpc"
        assert not data["report"]["analysis_ready"] and not data["report"]["stability_checked"]
        physical = [
            d
            for d in data["model"]["dof_map"]["entries"]
            if d["node_id"] == "b1" and d["dof"] == "UX"
        ]
        assert physical[0]["prescribed_value"] is None
    else:
        assert data["model"] is None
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
    assert preview.status_code == 200, preview.text
    reviewed = PlanPreview.model_validate(preview.json())
    assert reviewed.plan is None
    expected = "SOLVER_CAPABILITY_UNSUPPORTED" if enabled else "PLAN_MODEL_INVALID"
    assert reviewed.code == expected
    create = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=requested),
    )
    assert create.status_code == 422 and create.json()["code"] == expected, create.text
    assert (
        client.post(endpoint + "/compilation", headers=headers[2], json=settings).status_code == 404
    )
    assert (
        client.post(
            endpoint + "/analysis-plan-preview", headers=headers[2], json=requested
        ).status_code
        == 404
    )
    assert all(
        count(admin_engine, table, project) == 0
        for table in (ArtifactRow, JobRow, PlanRow, ResultSetRow)
    )
    assert revision_bytes(admin_engine, revision) == before
    (tmp_path / f"equal-gate-{enabled}-{settlement}.json").write_text(
        json.dumps(
            dict(
                compiler_policy=settings,
                compilation_status=compiled.status_code,
                preview_code=reviewed.code,
                plan_created=False,
                job_created=False,
                result_created=False,
                source_revision_unchanged=True,
                foreign_tenant_rejected=True,
            ),
            indent=2,
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    "damage,expected", [("conflict", "MPC_PRESCRIBED_CONFLICT"), ("body", "UNSUPPORTED_FEATURE")]
)
def test_equal_conflict_and_unsupported_body_fail_on_real_revision(
    http, pipeline, admin_engine, damage, expected
):
    client, headers, _, _ = http
    value = bars()
    settings = dict(constraint_policy="equal_2d_offline")
    if damage == "body":
        value["constraints"][0]["kind"] = "Body"
    else:
        value["supports"][1]["fixed_dofs"].append("UX")
        value["supports"][3]["fixed_dofs"].append("UX")
        settings["prescribed_displacements"] = [dict(node_id="b0", dof="UX", value=0.1)]
    prefix, revision = save(http, pipeline, value)
    before = revision_bytes(admin_engine, revision)
    response = client.post(
        prefix + f"/revisions/{revision}/compilation", headers=headers[0], json=settings
    )
    assert response.status_code == 422, response.text
    assert response.json()["model"] is None
    assert expected in {i["code"] for i in response.json()["report"]["issues"]}
    assert revision_bytes(admin_engine, revision) == before
    assert count(admin_engine, PlanRow, pipeline[3][0].project_id) == 0
