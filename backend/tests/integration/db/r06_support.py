import json

from tests.contracts.test_r06_surfaces import frontend_requests
from tests.r06_cases import dimension, document, source_profile


def save_source(http, pipeline, kind, *, value=None):
    client, headers, _, _ = http
    prefix = f"/api/v1/projects/{pipeline[3][0].project_id}"
    created = client.post(
        prefix + "/models",
        headers=headers[0],
        json=dict(name="R06 synthetic surface", dimension=dimension(kind)),
    )
    assert created.status_code == 201, created.text
    branch = prefix + f"/branches/{created.json()['branch']['branch_id']}"
    source = dict(
        source_document=json.dumps(value or document(kind)),
        source_profile=source_profile(kind),
        base_revision_id=None,
    )
    draft = client.post(branch + "/drafts", headers=headers[0], json=source)
    assert draft.status_code == 201, draft.text
    saved = client.post(
        branch + "/revisions",
        headers={**headers[0], "If-Match": created.headers["ETag"]},
        json={
            **source,
            "draft_id": draft.json()["draft"]["draft_id"],
            "draft_etag": draft.headers["ETag"],
        },
    )
    assert saved.status_code == 201, saved.text
    frozen = client.get(
        prefix + f"/revisions/{saved.json()['revision']['revision_id']}", headers=headers[0]
    )
    assert frozen.status_code == 200
    return prefix, frozen.json()


def review(http, prefix, frozen, registry, tmp_path):
    from fea_backend.domain.models import CanonicalModel

    model = CanonicalModel.model_validate(frozen["canonical_model"])
    request = frontend_requests([model], registry, tmp_path / "actual-ts-request.json")[0]
    return http[0].post(
        prefix + "/analysis-plans",
        headers=http[1][0],
        json=dict(
            revision_id=frozen["metadata"]["revision_id"], request=request.model_dump(mode="json")
        ),
    )
