"""Real immutable revision / authenticated HTTP / compiled plane traction checks."""

import json

import numpy as np
import pytest
from sqlalchemy import select, update

from fea_backend.domain.compilation import CompileSettings
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.security import ACTIONS
from fea_backend.infrastructure.db.mappings import CredentialRow, DraftRow, RevisionRow
from fea_backend.solvers.native.kernel import solve
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import registry as registry
from tests.integration.db.test_native_plans import native_request
from tests.integration.db.test_preprocessing import pipeline as pipeline
from tests.numerical.plane2d.test_frozen_loads import frozen_request

pytestmark = pytest.mark.postgres


def canonical(topology="q4", mode="plane-stress"):
    return CanonicalModel.model_validate(
        frozen_request(topology=topology, mode=mode)["model"]
    ).model_dump(mode="json")


def total_x(model):
    result = solve(model)
    return float(sum(result.loads[d.index, 0] for d in model.dof_map.entries if d.dof == "UX"))


def stored_bytes(engine, revision):
    with engine.connect() as connection:
        return tuple(
            connection.execute(
                select(
                    RevisionRow.source_bytes,
                    RevisionRow.canonical_bytes,
                    RevisionRow.publication_metadata,
                ).where(RevisionRow.id == revision)
            ).one()
        )


@pytest.mark.parametrize("topology", ["cst", "q4"])
@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
def test_real_revision_edge_traction_roundtrip_compile_and_old_version_solve(
    http, pipeline, admin_engine, tmp_path, topology, mode
):
    models, pre, identities, scopes, publish = pipeline
    document = canonical(topology, mode)
    publication, source = publish(document)
    revision = publication.revision.revision_id
    before = stored_bytes(admin_engine, revision)
    client, headers, _, _ = http
    prefix = f"/api/v1/projects/{scopes[0].project_id}/revisions/{revision}"
    detail = client.get(prefix, headers=headers[0])
    assert detail.status_code == 200
    assert detail.json()["canonical_model"]["loads"] == document["loads"]
    assert detail.json()["source_document"].encode() == source
    response = client.post(prefix + "/compilation", json={}, headers=headers[0])
    assert response.status_code == 200, response.text
    compiled = AnalysisModel.model_validate(response.json()["model"])
    assert response.headers["ETag"] == '"' + compiled.compiled_hash + '"'
    assert response.json()["report"]["analysis_ready"] is False
    assert len(compiled.dof_map.entries) == 8 and all(
        d.dof in {"UX", "UY"} for d in compiled.dof_map.entries
    )
    assert compiled.loads[0].edge == 1 and compiled.loads[0].kind == "edge_traction"
    assert compiled.loads[0].values == (1200.0, 0.0, 0.0)
    assert total_x(compiled) == pytest.approx(120.0, rel=1e-13)
    # New input publishes a new revision; the first frozen source/compiled model is retained.
    document["loads"][0]["value"][0] = 2400.0
    new_source = json.dumps(document).encode()
    with admin_engine.connect() as connection:
        draft_id = connection.scalar(
            select(DraftRow.id).where(DraftRow.branch_id == publication.branch.branch_id)
        )
    assert draft_id is not None
    current_draft = models.get_draft(identities[0], scopes[0].project_id, draft_id)
    draft = models.save_draft(
        identities[0],
        scopes[0].project_id,
        publication.branch.branch_id,
        new_source,
        "canonical-si/1",
        revision,
        draft_id=draft_id,
        if_match=current_draft.etag,
    )
    second = models.publish(
        identities[0],
        scopes[0].project_id,
        publication.branch.branch_id,
        draft.draft.draft_id,
        new_source,
        "canonical-si/1",
        revision,
        if_match=publication.etag,
        draft_etag=draft.etag,
    )
    changed = pre.compile(
        identities[0], scopes[0].project_id, second.revision.revision_id, CompileSettings()
    ).model
    original = pre.compile(identities[0], scopes[0].project_id, revision, CompileSettings()).model
    assert changed is not None and original is not None
    assert changed.revision_hash != original.revision_hash
    assert changed.compiled_hash != original.compiled_hash
    assert original.compiled_hash == compiled.compiled_hash
    assert total_x(changed) == pytest.approx(240.0, rel=1e-13)
    assert total_x(original) == pytest.approx(120.0, rel=1e-13)
    np.testing.assert_allclose(
        solve(changed).displacements, 2 * solve(original).displacements, rtol=2e-12, atol=1e-22
    )
    assert stored_bytes(admin_engine, revision) == before
    request = native_request("c").model_dump(mode="json")
    request["analysis"]["output_fields"] = ["nodal_translation", "support_force"]
    preview = client.post(prefix + "/analysis-plan-preview", json=request, headers=headers[0])
    assert preview.status_code == 200, preview.text
    assert preview.json()["plan"] is None and not preview.json()["persisted"]
    (tmp_path / f"frozen-edge-{topology}-{mode}.json").write_text(
        json.dumps(
            dict(
                topology=topology,
                mode=mode,
                old_revision_hash=original.revision_hash,
                new_revision_hash=changed.revision_hash,
                old_compiled_hash=original.compiled_hash,
                new_compiled_hash=changed.compiled_hash,
                old_force_x_N=total_x(original),
                new_force_x_N=total_x(changed),
                old_revision_unchanged=True,
                production_plane_plan=False,
            ),
            indent=2,
        ),
        encoding="utf-8",
    )


def test_physical_z_traction_is_frozen_as_invalid_and_never_compiled(http, pipeline):
    document = canonical()
    document["loads"][0]["value"][2] = 1.0
    published, _ = pipeline[4](document)
    assert any(i.code == "OUT_OF_PLANE_LOAD" for i in published.revision.validation.issues)
    prefix = (
        f"/api/v1/projects/{pipeline[3][0].project_id}/revisions/{published.revision.revision_id}"
    )
    response = http[0].post(prefix + "/compilation", json={}, headers=http[1][0])
    assert response.status_code == 422 and response.json()["model"] is None
    assert any(
        i["code"] == "OUT_OF_PLANE_LOAD" and i["pointer"] == "/loads/0/value/2"
        for i in response.json()["report"]["issues"]
    )


def test_frozen_traction_compile_stays_scoped_to_authorized_project(http, pipeline):
    published, _ = pipeline[4](canonical())
    prefix = (
        f"/api/v1/projects/{pipeline[3][0].project_id}/revisions/{published.revision.revision_id}"
    )
    assert http[0].post(prefix + "/compilation", json={}).status_code == 401
    foreign = prefix.replace(str(pipeline[3][0].project_id), str(pipeline[3][1].project_id))
    assert http[0].post(foreign + "/compilation", json={}, headers=http[1][1]).status_code == 404
    assert http[0].post(prefix + "/compilation", json={}, headers=http[1][0]).status_code == 200


def test_loaded_plane_geometry_requires_manage_scope_and_keeps_revision_on_denial(
    http, pipeline, admin_engine
):
    document = canonical()
    published, _ = pipeline[4](document)
    prefix = f"/api/v1/projects/{pipeline[3][0].project_id}"
    response = http[0].post(
        prefix + f"/branches/{published.branch.branch_id}/model-proposals",
        headers=http[1][0],
        json=dict(
            base_revision_id=str(published.revision.revision_id),
            expected_head_etag=published.etag,
            commands=[
                dict(
                    op="MoveNode",
                    node_id="n:1:1",
                    expected_coordinates=[1.0, 1.0, 0.0],
                    coordinates=[1.1, 1.0, 0.0],
                )
            ],
        ),
    )
    assert response.status_code == 201, response.text
    proposal = response.json()
    assert proposal["protected_domains"] == ["loads"]
    assert proposal["candidate"]["loads"] == document["loads"]
    with admin_engine.begin() as connection:
        connection.execute(
            update(CredentialRow)
            .where(CredentialRow.user_id == pipeline[3][0].principal_id)
            .values(scopes=sorted(ACTIONS - {"project:manage"}))
        )
    denied = http[0].post(
        prefix + f"/model-proposals/{proposal['proposal_id']}/apply",
        headers={
            **http[1][0],
            "If-Match": published.etag,
            "Idempotency-Key": "frozen-plane-geometry",
        },
        json={},
    )
    assert denied.status_code == 403
    current = pipeline[0].branches(
        pipeline[2][0], pipeline[3][0].project_id, published.branch.model_id
    )
    assert current[0].head_revision_id == published.revision.revision_id
