"""Actual generated shell mesh remains bound through modal child and queries."""

import pytest

from fea_backend.domain.execution import PublishedModalResult
from tests.contracts.test_modal_pipeline import modal_request
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_r10_mesh import source_model
from tests.integration.db.test_r11_modal import http as http
from tests.integration.db.test_r11_modal import jobs as jobs
from tests.integration.db.test_r11_modal import modal_store as modal_store
from tests.integration.db.test_r11_modal import pipeline as pipeline
from tests.integration.db.test_r11_modal import registry as registry

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize("kind", ["wall-piers", "shell-thick"])
def test_generated_shell_modal_freezes_mesh_and_mass(http, pipeline, kind):
    client, headers, worker, _ = http
    source = source_model(kind).model_dump(mode="json")
    for material in source["materials"]:
        material["mass_density"] = 2500.0  # Declared synthetic test density, kg/m3.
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
    if kind == "shell-thick":
        request["settings"]["compiler"]["constraint_policy"] = "spatial_rigid_3d"
    else:
        assert request["settings"]["compiler"]["constraint_policy"] == "spatial_rigid_3d"
    request["settings"]["modal"]["mass"] = dict(element_self_mass=True)
    request["settings"]["modal"]["settings"]["modes"] = 1
    created = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=request),
    )
    if kind == "shell-thick":
        # A modal request may not override a mesh's frozen static-only policy.
        assert created.status_code == 409 and created.json()["code"] == "MESH_COMPILER_CONFLICT"
        return
    assert created.status_code == 201, created.text
    plan = created.json()["plan"]
    assert plan["execution"]["modal"]["mesh"] == plan["execution"]["mesh"]
    assert plan["execution"]["modal"]["source_revision_hash"] == plan["revision_hash"]
    submitted = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "r11-generated-modal-mesh"},
        json=dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"]),
    )
    assert submitted.status_code == 202, submitted.text
    result = worker.tick()
    assert isinstance(result, PublishedModalResult), result
    assert result.header.normalization.mesh.mesh_hash == mesh["mesh_hash"]
    assert len(result.header.dofs) > len(source["nodes"])
    page = client.post(
        prefix + f"/results/{result.result_id}/modal-shapes",
        headers=headers[0],
        json=dict(mode_id="mode:1", limit=1000),
    )
    assert page.status_code == 200, page.text
    assert len(page.json()["rows"]) == len(result.header.dofs)
    assert page.json()["shape_is_physical_displacement"] is False
    assert result.header.normalization.quality.status == "passed"
    geometry = client.get(
        prefix + f"/results/{result.result_id}/modal-geometry", headers=headers[0]
    )
    assert geometry.status_code == 200, geometry.text
    mapping = geometry.json()["geometry"]
    assert mapping["mesh_hash"] == mesh["mesh_hash"]
    assert {e["source_id"] for e in mapping["elements"]} <= {e["id"] for e in source["elements"]}
    assert {n["node_id"] for n in mapping["nodes"]} == {d.node_id for d in result.header.dofs}
    assert result.header.geometry == plan_to_geometry(plan)
    trace = client.post(
        prefix + f"/results/{result.result_id}/modal-contributions",
        headers=headers[0],
        json=dict(limit=200),
    )
    assert trace.status_code == 200, trace.text
    assert trace.json()["next_offset"] is None
    assert {r["original_source_id"] for r in trace.json()["rows"]} <= {
        e["id"] for e in source["elements"]
    }


def plan_to_geometry(plan):
    from fea_backend.domain.modal_geometry import ModalViewGeometry

    return ModalViewGeometry.model_validate(plan["execution"]["modal"]["geometry"])
