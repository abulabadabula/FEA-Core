"""Real HTTP numeric-range failures never reserve or publish mesh artifacts."""

import json
from uuid import UUID

import pytest

from fea_backend.domain.mesh import MESH_PROFILES, MeshBuildResult, MeshCapabilities
from fea_backend.domain.models import CanonicalModel
from fea_backend.sdk import FEAClient
from fea_backend.solvers.native.plane_verification import benchmark_model
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_meshing import count_inputs
from tests.integration.db.test_native_plans import revision_bytes
from tests.integration.db.test_plane_production import http as http
from tests.integration.db.test_plane_production import registry as registry
from tests.integration.db.test_preprocessing import pipeline as pipeline
from tests.numerical.meshing.test_acceptance import settings_for

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize("profile", MESH_PROFILES, ids=lambda p: p.generator_version)
@pytest.mark.parametrize("scale,opposite", [(1e160, False), (1e308, True)])
def test_real_profile_discovery_and_range_rejection_without_artifact(
    http, pipeline, admin_engine, tmp_path, profile, scale, opposite
):
    client, headers, _, _ = http
    value = benchmark_model()
    for node in value["nodes"]:
        node["coordinates"] = [
            (2 * x - 1) * scale if opposite and axis < 2 else x * scale
            for axis, x in enumerate(node["coordinates"])
        ]
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(value).model_dump(mode="json")
    )
    before = revision_bytes(admin_engine, revision)
    endpoint = prefix + f"/revisions/{revision}"
    response = client.get(endpoint + "/mesh-capabilities", headers=headers[0])
    assert response.status_code == 200, response.text
    caps = MeshCapabilities.model_validate(response.json())
    assert caps.profiles == MESH_PROFILES
    with FEAClient(
        "http://127.0.0.1",
        headers[0]["Authorization"].split(" ", 1)[1],
        transport=client._transport,
    ) as sdk:
        assert sdk.mesh_capabilities(pipeline[3][0].project_id, UUID(revision)) == caps
    assert caps.maximum_geometry_span_m < scale
    settings = settings_for(profile, scale).model_dump(mode="json")
    validated = client.post(endpoint + "/mesh-validation", headers=headers[0], json=settings)
    assert validated.status_code == 200, validated.text
    result = MeshBuildResult.model_validate(validated.json())
    assert result.mesh is None and not result.quality.passed
    assert result.quality.issues[0].code == "MESH_NUMERIC_RANGE"
    rejected = client.post(endpoint + "/meshes", headers=headers[0], json=settings)
    assert (rejected.status_code, rejected.json()["code"]) == (422, "MESH_INVALID")
    assert count_inputs(admin_engine, revision) == 0
    assert revision_bytes(admin_engine, revision) == before
    assert client.get(endpoint + "/mesh-capabilities", headers=headers[2]).status_code == 404
    (
        tmp_path / f"acceptance-range-{profile.generator_version.split('/')[0]}-{scale}.json"
    ).write_text(
        json.dumps(
            dict(
                profile=profile.generator_version,
                scale=scale,
                opposite=opposite,
                capabilities=caps.model_dump(mode="json"),
                quality=result.quality.model_dump(mode="json"),
                artifact_count=0,
                source_revision_unchanged=True,
                foreign_tenant_rejected=True,
            ),
            indent=2,
        ),
        encoding="utf-8",
    )
