"""Real generated modal mesh setup shared by the S2 browser acceptance."""

from tests.contracts.test_modal_pipeline import modal_request
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_r10_mesh import source_model


def seed_mesh_job(http, pipeline):
    client, headers, _, _ = http
    source = source_model("wall-piers").model_dump(mode="json")
    for material in source["materials"]:
        material["mass_density"] = 2500.0
    prefix, revision = save(http, pipeline, source)
    endpoint = prefix + f"/revisions/{revision}"
    settings = dict(
        generator="generate", generator_version="structured-cartesian/1", target_size_m=1.0
    )
    preview = client.post(endpoint + "/mesh-validation", headers=headers[0], json=settings)
    assert preview.status_code == 200, preview.text
    saved = client.post(endpoint + "/meshes", headers=headers[0], json=settings)
    assert saved.status_code == 201, saved.text
    mesh = saved.json()
    request = modal_request().model_dump(mode="json")
    request["settings"]["mesh"] = dict(
        artifact_id=mesh["artifact"]["artifact_id"], mesh_hash=mesh["mesh_hash"]
    )
    request["settings"]["compiler"] = preview.json()["mesh"]["compiler_settings"]
    assert request["settings"]["compiler"]["constraint_policy"] == "spatial_rigid_3d"
    request["settings"]["modal"]["mass"] = dict(element_self_mass=True)
    request["settings"]["modal"]["settings"]["modes"] = 1
    response = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=request),
    )
    assert response.status_code == 201, response.text
    plan = response.json()["plan"]
    job = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "r12-compiled-mesh"},
        json=dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"]),
    )
    assert job.status_code == 202, job.text
    return job.json()["job_id"]
