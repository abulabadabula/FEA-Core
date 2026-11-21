import json

from tests.r05_cases import document, source_profile


def save_source(http, pipeline, dimension, *, scenario="base", roll=0):
    client, headers, _, _ = http
    prefix = f"/api/v1/projects/{pipeline[3][0].project_id}"
    created = client.post(
        prefix + "/models",
        headers=headers[0],
        json=dict(name="R05 synthetic frontend beam", dimension=dimension),
    )
    assert created.status_code == 201, created.text
    branch = prefix + f"/branches/{created.json()['branch']['branch_id']}"
    source = dict(
        source_document=json.dumps(document(dimension, scenario=scenario, roll=roll)),
        source_profile=source_profile(dimension),
        base_revision_id=None,
    )
    draft = client.post(branch + "/drafts", headers=headers[0], json=source)
    assert draft.status_code == 201, draft.text
    saved = client.post(
        branch + "/revisions",
        json={
            **source,
            "draft_id": draft.json()["draft"]["draft_id"],
            "draft_etag": draft.headers["ETag"],
        },
        headers={**headers[0], "If-Match": created.headers["ETag"]},
    )
    assert saved.status_code == 201, saved.text
    revision = saved.json()["revision"]["revision_id"]
    frozen = client.get(prefix + f"/revisions/{revision}", headers=headers[0])
    assert frozen.status_code == 200
    return prefix, frozen.json()


def review(http, prefix, frozen, dimension, *, baseline=0, settings=None):
    client, headers, _, _ = http
    caps = client.get(prefix + "/capabilities", headers=headers[0]).json()
    engine = next(c for c in caps if c["engine"] == f"native-{dimension}d")
    compiler = (
        dict(prescribed_displacements=[dict(node_id="node:1", dof="UY", value=baseline)])
        if baseline
        else {}
    )
    request = dict(
        analysis=dict(
            kind="linear_static",
            case_ids=[
                c["id"]
                for c in frozen["canonical_model"]["load_cases"]
                + frozen["canonical_model"]["load_combinations"]
            ],
            output_fields=[
                "nodal_translation",
                "nodal_rotation",
                "support_force",
                "support_moment",
                "member_force",
                "member_displacement",
            ],
            wall_time_seconds=60,
            memory_mib=512,
        ),
        solver={
            "mode": "explicit",
            **{k: engine[k] for k in ("engine", "engine_version", "adapter_version")},
        },
        settings=dict(compiler=compiler, postprocessing={}, **(settings or {})),
    )
    return client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=frozen["metadata"]["revision_id"], request=request),
    )


def submit(http, prefix, plan, key):
    client, headers, _, _ = http
    body = dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"])
    response = client.post(
        prefix + "/analysis-jobs", headers={**headers[0], "Idempotency-Key": key}, json=body
    )
    assert response.status_code == 202, response.text
    return response, body
