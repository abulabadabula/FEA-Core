import json

from fea_backend.domain.models import CanonicalModel
from tests.contracts.test_r06_surfaces import frontend_requests
from tests.r07_cases import document


def save_source(http, pipeline, kind, value=None):
    client, headers, _, _ = http
    prefix = f"/api/v1/projects/{pipeline[3][0].project_id}"
    created = client.post(
        prefix + "/models", headers=headers[0], json=dict(name="R07 synthetic " + kind, dimension=3)
    )
    assert created.status_code == 201, created.text
    branch = prefix + f"/branches/{created.json()['branch']['branch_id']}"
    source = dict(
        source_document=json.dumps(document(kind) if value is None else value),
        source_profile="frontend-fea3d-workspace-v1",
        base_revision_id=None,
    )
    draft = client.post(branch + "/drafts", headers=headers[0], json=source)
    assert draft.status_code == 201, draft.text
    frozen = client.post(
        branch + "/revisions",
        headers={**headers[0], "If-Match": created.headers["ETag"]},
        json={
            **source,
            "draft_id": draft.json()["draft"]["draft_id"],
            "draft_etag": draft.headers["ETag"],
        },
    )
    assert frozen.status_code == 201, frozen.text
    value = client.get(
        prefix + f"/revisions/{frozen.json()['revision']['revision_id']}", headers=headers[0]
    )
    assert value.status_code == 200
    return prefix, value.json()


def review(http, prefix, frozen, registry, tmp_path, baseline=0, prescribed=None):
    model = CanonicalModel.model_validate(frozen["canonical_model"])
    request = frontend_requests([model], registry, tmp_path / "actual-ts-request.json")[
        0
    ].model_dump(mode="json")
    if baseline:
        request["settings"]["compiler"]["prescribed_displacements"] = [
            dict(node_id=s.node_id, dof="UX", value=baseline)
            for s in model.supports
            if "UX" in s.fixed_dofs
        ]
    if prescribed is not None:
        request["settings"]["compiler"]["prescribed_displacements"] = prescribed
    return http[0].post(
        prefix + "/analysis-plans",
        headers=http[1][0],
        json=dict(revision_id=frozen["metadata"]["revision_id"], request=request),
    )
