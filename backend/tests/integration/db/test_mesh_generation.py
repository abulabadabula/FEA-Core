"""Generated inputs through real authorization/storage and explicit derived revisions."""

import json
from uuid import UUID

import pytest

from fea_backend.domain.execution import PublishedResult
from fea_backend.domain.mesh import AnalysisMesh, MeshRequest, MeshSettings
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import content_hash
from fea_backend.preprocessing.meshing import build_mesh
from fea_backend.sdk import FEAClient
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_meshing import count_inputs
from tests.integration.db.test_native_plans import revision_bytes
from tests.integration.db.test_plane_production import http as http
from tests.integration.db.test_plane_production import registry as registry
from tests.integration.db.test_preprocessing import pipeline as pipeline
from tests.numerical.meshing.test_generation import source
from tests.numerical.plane2d.test_production import plan_input

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize("topology", ["plane3", "plane4"])
@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
def test_generated_mesh_private_publication_and_explicit_derived_revision_worker(
    http, pipeline, admin_engine, tmp_path, topology, mode
):
    client, headers, worker, _ = http
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(source(mode)).model_dump(mode="json")
    )
    before = revision_bytes(admin_engine, revision)
    project = pipeline[3][0].project_id
    settings = MeshSettings.model_validate(
        dict(
            generator="generate",
            generator_version="structured-rectangle/1",
            target_size_m=0.5,
            generation=dict(output_topology=topology),
        )
    )
    with FEAClient(
        "http://127.0.0.1",
        headers[0]["Authorization"].split(" ", 1)[1],
        transport=client._transport,
    ) as sdk:
        validated = sdk.validate_mesh(project, UUID(revision), settings)
        assert validated.mesh is not None and count_inputs(admin_engine, revision) == 0
        published = sdk.publish_mesh(project, UUID(revision), settings)
    response = client.get(
        prefix + f"/artifacts/{published.artifact.artifact_id}/download", headers=headers[0]
    )
    assert response.status_code == 200, response.text
    mesh = AnalysisMesh.model_validate_json(response.content)
    assert mesh == validated.mesh and mesh.revision_hash == content_hash(
        mesh.generation.source_model
    )
    assert mesh.generation.generated_model_hash == content_hash(mesh.generation.generated_model)
    assert published.artifact.revision_id == UUID(revision) and published.artifact.kind == "input"
    assert count_inputs(admin_engine, revision) == 1
    assert (
        client.post(
            prefix + f"/revisions/{revision}/meshes", json=settings.model_dump(mode="json")
        ).status_code
        == 401
    )
    assert (
        client.post(
            prefix + f"/revisions/{revision}/meshes",
            json=settings.model_dump(mode="json"),
            headers=headers[2],
        ).status_code
        == 404
    )
    assert (
        client.get(
            prefix + f"/artifacts/{published.artifact.artifact_id}/download", headers=headers[2]
        ).status_code
        == 404
    )
    # The existing planner has no mesh-artifact selector yet. Explicitly publish the
    # generated canonical input as a separate revision; never spoof the source hash.
    _, derived_revision = save(
        http, pipeline, mesh.generation.generated_model.model_dump(mode="json")
    )
    explicit = build_mesh(
        MeshRequest(model=mesh.generation.generated_model, revision_id=UUID(derived_revision))
    )
    assert explicit.mesh is not None
    requested = plan_input(
        dict(compiler=explicit.mesh.compiler_settings.model_dump(mode="json"), postprocessing={}),
        ("nodal_translation", "support_force", "plane_stress"),
        cases=("case:1",),
    ).model_dump(mode="json")
    created = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=derived_revision, request=requested),
    )
    assert created.status_code == 201, created.text
    plan = created.json()["plan"]
    assert plan["execution"]["compiled_hash"] == explicit.mesh.compiled_hash
    assert plan["execution"]["compiled_hash"] != mesh.compiled_hash
    submitted = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": f"generated-{topology}-{mode}"},
        json=dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"]),
    )
    assert submitted.status_code == 202, submitted.text
    numeric = worker.tick()
    assert (
        isinstance(numeric, PublishedResult)
        and numeric.quality == "passed"
        and numeric.measurements.exit_code == 0
    )
    response = client.post(
        prefix + f"/results/{numeric.result_id}/queries",
        headers=headers[0],
        json=dict(field="plane_stress", components=["SXX", "SZZ"]),
    )
    assert response.status_code == 200, response.text
    rows = response.json()["rows"]
    assert len(rows) == len(mesh.elements) * (1 if topology == "plane3" else 4)
    parents = {v.generated_id: v.source_id for v in mesh.generation.element_sources}
    maps = {m.source_entity_id: m for m in mesh.source_map if m.entity_kind == "element"}
    for row in rows:
        assert row["analysis_entity_id"] in maps[parents[row["entity_id"]]].analysis_entity_ids
        assert row["components"] == pytest.approx(
            [1200, 360 if mode == "plane-strain" else 0], abs=2e-7
        )
    assert revision_bytes(admin_engine, revision) == before
    (tmp_path / f"generated-mesh-{topology}-{mode}.json").write_text(
        json.dumps(
            dict(
                topology=topology,
                mode=mode,
                revision_id=revision,
                derived_revision_id=derived_revision,
                mesh_hash=mesh.mesh_hash,
                cache_key=mesh.cache_key,
                source_revision_hash=mesh.revision_hash,
                generated_model_hash=mesh.generation.generated_model_hash,
                artifact_id=str(published.artifact.artifact_id),
                artifact_checksum=published.artifact.checksum,
                plan_id=str(numeric.plan_id),
                result_id=str(numeric.result_id),
                source_compiled_hash=mesh.compiled_hash,
                derived_compiled_hash=explicit.mesh.compiled_hash,
                quality=numeric.quality,
                child_exit_code=numeric.measurements.exit_code,
                node_count=len(mesh.nodes),
                element_count=len(mesh.elements),
                stress_rows=len(rows),
                sdk_asgi=True,
                validation_read_only=True,
                source_revision_unchanged=True,
                foreign_tenant_rejected=True,
                source_mapping_checked=True,
                separate_derived_revision=True,
                mesh_consumed_by_plan=False,
            ),
            indent=2,
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize("failure", ["unsupported", "budget"])
def test_invalid_generated_mesh_never_reserves_an_artifact(http, pipeline, admin_engine, failure):
    client, headers, _, _ = http
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(source()).model_dump(mode="json")
    )
    settings = dict(
        generator="generate", generator_version="structured-rectangle/1", target_size_m=0.5
    )
    if failure == "unsupported":
        settings["generator_version"] = "structured-rectangle/99"
    else:
        settings["max_elements"] = 2
    endpoint = prefix + f"/revisions/{revision}"
    validation = client.post(endpoint + "/mesh-validation", headers=headers[0], json=settings)
    assert validation.status_code == 200 and not validation.json()["quality"]["passed"]
    published = client.post(endpoint + "/meshes", headers=headers[0], json=settings)
    assert published.status_code == 422 and published.json()["code"] == "MESH_INVALID"
    assert count_inputs(admin_engine, revision) == 0
