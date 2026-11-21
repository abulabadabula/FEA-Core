"""Actual HTTP, scoped PostgreSQL, immutable proposal and branch transaction checks."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import UUID

import pytest
from psycopg import sql
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError

from fea_backend.domain.models import CanonicalModel
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.mappings import MembershipRow, ModelProposalRow, RevisionRow
from fea_backend.infrastructure.db.proposals import PostgresProposalRepository
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import registry as registry
from tests.integration.db.test_preprocessing import pipeline as pipeline

pytestmark = pytest.mark.postgres


def test_model_command_caps_fail_closed_without_required_grants(
    http, pipeline, admin_engine, app_engine
):
    path = f"/api/v1/projects/{pipeline[3][0].project_id}/model-command-capabilities"
    response = http[0].get(path, headers=http[1][0])
    assert response.status_code == 200 and response.json()["automatic_engineering_fills"] is False
    assert response.headers["Cache-Control"] == "private, no-store"
    role = app_engine.url.username
    with admin_engine.begin() as conn:
        conn.connection.driver_connection.execute(
            sql.SQL("REVOKE INSERT ON fea.model_proposals FROM {}").format(sql.Identifier(role))
        )
    try:
        response = http[0].get(path, headers=http[1][0])
        assert (
            response.status_code == 503 and response.json()["code"] == "MODEL_COMMANDS_UNAVAILABLE"
        )
    finally:
        with admin_engine.begin() as conn:
            conn.connection.driver_connection.execute(
                sql.SQL("GRANT INSERT ON fea.model_proposals TO {}").format(sql.Identifier(role))
            )


def prepare(http, pipeline, cantilever, commands=None):
    published, _ = pipeline[4](cantilever)
    project = pipeline[3][0].project_id
    branch = published.branch.branch_id
    body = {
        "base_revision_id": str(published.revision.revision_id),
        "expected_head_etag": published.etag,
        "commands": commands
        or [
            {
                "op": "MoveNode",
                "node_id": "node:2",
                "expected_coordinates": [3.0, 0.0, 0.0],
                "coordinates": [4.0, 0.0, 0.0],
            }
        ],
    }
    prefix = f"/api/v1/projects/{project}"
    response = http[0].post(
        prefix + f"/branches/{branch}/model-proposals", headers=http[1][0], json=body
    )
    assert response.status_code == 201, response.text
    return prefix, published, response.json()


def apply(http, prefix, proposal, key="proposal-test", etag=None):
    return http[0].post(
        prefix + f"/model-proposals/{proposal['proposal_id']}/apply",
        headers={
            **http[1][0],
            "If-Match": etag or proposal["request"]["expected_head_etag"],
            "Idempotency-Key": key,
        },
    )


def test_proposal_preview_is_immutable_and_apply_replay_preserves_source_refs(
    http, pipeline, cantilever, admin_engine, tmp_path
):
    prefix, published, proposal = prepare(http, pipeline, cantilever)
    normalized = CanonicalModel.model_validate(cantilever).model_dump(mode="json")
    before = (
        http[0]
        .get(prefix + f"/models/{published.branch.model_id}/branches", headers=http[1][0])
        .json()[0]
    )
    assert before["head_revision_id"] == str(published.revision.revision_id)
    assert proposal["candidate"]["materials"] == normalized["materials"]
    assert proposal["candidate"]["loads"] == normalized["loads"]
    assert proposal["analysis_ready"] is False and proposal["diff"][0]["domain"] == "nodes"
    actual = apply(http, prefix, proposal)
    assert actual.status_code == 200, actual.text
    assert apply(http, prefix, proposal).json() == actual.json()
    assert apply(http, prefix, proposal, key="different").status_code == 409
    revision = actual.json()["revision"]["revision_id"]
    detail = http[0].get(prefix + f"/revisions/{revision}", headers=http[1][0]).json()
    assert detail["canonical_model"]["loads"] == normalized["loads"]
    assert detail["canonical_model"]["materials"] == normalized["materials"]
    assert detail["metadata"]["provenance"]["proposal_id"] == proposal["proposal_id"]
    # Returned nested data is an independent snapshot; mutating it cannot edit the stored proposal.
    proposal["candidate"]["metadata"]["injected"] = True
    stored = (
        http[0]
        .get(prefix + f"/model-proposals/{proposal['proposal_id']}", headers=http[1][0])
        .json()
    )
    assert "injected" not in stored["candidate"]["metadata"]
    with admin_engine.connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(RevisionRow)
                .where(RevisionRow.model_id == published.branch.model_id)
            )
            == 2
        )
    (tmp_path / "proposal-acceptance.json").write_text(
        json.dumps(
            {
                "proposal_id": proposal["proposal_id"],
                "base_revision": str(published.revision.revision_id),
                "applied_revision": revision,
                "candidate_hash": proposal["candidate_hash"],
                "idempotent_replay": True,
                "preserved_properties_and_loads": True,
                "preview_head_unchanged": True,
            }
        ),
        encoding="utf-8",
    )


def test_proposal_cross_tenant_project_and_missing_etag_are_rejected(http, pipeline, cantilever):
    prefix, published, proposal = prepare(http, pipeline, cantilever)
    client, headers, _, _ = http
    for index in (1, 2):
        wrong = (
            f"/api/v1/projects/{pipeline[3][index].project_id}"
            f"/model-proposals/{proposal['proposal_id']}"
        )
        assert client.get(wrong, headers=headers[index]).status_code == 404
        assert (
            client.post(
                wrong + "/apply",
                headers={
                    **headers[index],
                    "If-Match": published.etag,
                    "Idempotency-Key": "foreign",
                },
            ).status_code
            == 404
        )
    assert (
        client.post(
            prefix + f"/model-proposals/{proposal['proposal_id']}/apply",
            headers={**headers[0], "Idempotency-Key": "missing"},
        ).status_code
        == 428
    )
    assert apply(http, prefix, proposal, etag='"stale"').status_code == 412


def test_proposal_concurrent_duplicate_commits_one_revision(
    http, pipeline, cantilever, admin_engine
):
    prefix, published, proposal = prepare(http, pipeline, cantilever)
    with ThreadPoolExecutor(2) as executor:
        results = list(executor.map(lambda _: apply(http, prefix, proposal), range(2)))
    assert [r.status_code for r in results] == [200, 200], [r.text for r in results]
    assert results[0].json() == results[1].json()
    with admin_engine.connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(RevisionRow)
                .where(RevisionRow.model_id == published.branch.model_id)
            )
            == 2
        )


def test_different_proposals_cannot_overwrite_concurrent_head(
    http, pipeline, cantilever, admin_engine
):
    prefix, published, first = prepare(http, pipeline, cantilever)
    body = {
        **first["request"],
        "commands": [
            {
                "op": "MoveNode",
                "node_id": "node:2",
                "expected_coordinates": [3.0, 0.0, 0.0],
                "coordinates": [5.0, 0.0, 0.0],
            }
        ],
    }
    second = (
        http[0]
        .post(
            prefix + f"/branches/{published.branch.branch_id}/model-proposals",
            headers=http[1][0],
            json=body,
        )
        .json()
    )
    with ThreadPoolExecutor(2) as executor:
        results = list(
            executor.map(
                lambda pair: apply(http, prefix, pair[0], key=pair[1]),
                [(first, "first"), (second, "second")],
            )
        )
    assert sorted(r.status_code for r in results) == [200, 412], [r.text for r in results]
    with admin_engine.connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(RevisionRow)
                .where(RevisionRow.model_id == published.branch.model_id)
            )
            == 2
        )


def test_failed_apply_rolls_back_revision_head_and_receipt(
    http, pipeline, cantilever, admin_engine, monkeypatch
):
    prefix, published, proposal = prepare(http, pipeline, cantilever)

    def fail(*args):
        raise BackendError("TEST_INJECTED_FAILURE", "Actual transaction must roll back")

    with monkeypatch.context() as patch:
        patch.setattr(PostgresProposalRepository, "record", fail)
        assert apply(http, prefix, proposal).status_code == 503
    with admin_engine.connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(RevisionRow)
                .where(RevisionRow.model_id == published.branch.model_id)
            )
            == 1
        )
    branch = (
        http[0]
        .get(prefix + f"/models/{published.branch.model_id}/branches", headers=http[1][0])
        .json()[0]
    )
    assert (
        branch["head_revision_id"] == str(published.revision.revision_id)
        and branch["version"] == published.branch.version
    )
    assert apply(http, prefix, proposal).status_code == 200


def test_invalid_batch_never_publishes_partial_commands(http, pipeline, cantilever, admin_engine):
    commands = [
        {"op": "AddNode", "node": {"id": "new", "coordinates": [8.0, 0.0, 0.0]}},
        {
            "op": "AddFrame",
            "frame": {
                "id": "bad",
                "kind": "frame2d",
                "node_ids": ["new", "missing"],
                "section_id": "sec:1",
            },
        },
    ]
    prefix, published, proposal = prepare(http, pipeline, cantilever, commands)
    assert any(i["severity"] == "error" for i in proposal["issues"])
    assert apply(http, prefix, proposal).status_code == 422
    with admin_engine.connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(RevisionRow)
                .where(RevisionRow.model_id == published.branch.model_id)
            )
            == 1
        )


def test_protected_edits_require_current_manage_authority(http, pipeline, cantilever, admin_engine):
    command = {
        "op": "SetSupport",
        "node_id": "node:1",
        "expected": cantilever["supports"][0],
        "support": {"node_id": "node:1", "fixed_dofs": ["UX", "UY"]},
    }
    prefix, published, proposal = prepare(http, pipeline, cantilever, [command])
    assert proposal["protected_domains"] == ["supports"]
    # A narrower currently authenticated credential retains read/write/apply, but not manage.
    from fea_backend.domain.security import ACTIONS
    from fea_backend.infrastructure.db.mappings import CredentialRow

    with admin_engine.begin() as conn:
        conn.execute(
            update(CredentialRow)
            .where(CredentialRow.user_id == pipeline[3][0].principal_id)
            .values(scopes=sorted(ACTIONS - {"project:manage"}))
        )
    assert apply(http, prefix, proposal).status_code == 403
    branch = (
        http[0]
        .get(prefix + f"/models/{published.branch.model_id}/branches", headers=http[1][0])
        .json()[0]
    )
    assert branch["head_revision_id"] == str(published.revision.revision_id)


def test_revision_undo_redo_creates_history_and_never_loses_loads(http, pipeline, cantilever):
    prefix, published, proposal = prepare(http, pipeline, cantilever)
    first = apply(http, prefix, proposal).json()

    def restore(target, base, key):
        body = {
            "base_revision_id": base["revision"]["revision_id"],
            "expected_head_etag": base["etag"],
            "restore_revision_id": target,
        }
        response = http[0].post(
            prefix + f"/branches/{published.branch.branch_id}/model-proposals",
            headers=http[1][0],
            json=body,
        )
        assert response.status_code == 201, response.text
        result = apply(http, prefix, response.json(), key=key)
        assert result.status_code == 200, result.text
        return result.json()

    undone = restore(str(published.revision.revision_id), first, "undo")
    assert undone["revision"]["content_hash"] == published.revision.content_hash
    redone = restore(first["revision"]["revision_id"], undone, "redo")
    assert redone["revision"]["content_hash"] == first["revision"]["content_hash"]
    assert redone["revision"]["revision_id"] != first["revision"]["revision_id"]
    assert apply(http, prefix, proposal).json() == first


def test_membership_revocation_after_preview_prevents_application(
    http, pipeline, cantilever, admin_engine
):
    prefix, published, proposal = prepare(http, pipeline, cantilever)
    with admin_engine.begin() as conn:
        conn.execute(
            update(MembershipRow)
            .where(MembershipRow.user_id == pipeline[3][0].principal_id)
            .values(active=False)
        )
    assert apply(http, prefix, proposal).status_code in {401, 404}
    with admin_engine.connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(RevisionRow)
                .where(RevisionRow.model_id == published.branch.model_id)
            )
            == 1
        )


def test_proposal_database_rows_are_append_only(http, pipeline, cantilever, app_engine):
    _, _, proposal = prepare(http, pipeline, cantilever)
    scope = pipeline[0]._scope(pipeline[2][0], pipeline[3][0].project_id, write=True)
    with pipeline[0].work(scope) as uow:
        # Runtime ACL and FORCE RLS reject direct history mutation, not just the HTTP API.
        with pytest.raises(DBAPIError):
            uow._active().execute(
                update(ModelProposalRow)
                .where(ModelProposalRow.id == UUID(proposal["proposal_id"]))
                .values(proposal_hash="forged")
            )


@pytest.mark.parametrize("dimension", [2, 3])
def test_parameter_template_updates_real_revision_and_preserves_library(
    http, pipeline, cantilever, dimension, tmp_path
):
    project = pipeline[3][0].project_id
    prefix = f"/api/v1/projects/{project}"
    if dimension == 2:
        published, _ = pipeline[4](cantilever)
    else:
        created = (
            http[0]
            .post(
                prefix + "/models",
                headers=http[1][0],
                json={"name": "Spatial proposal template", "dimension": 3},
            )
            .json()
        )
        source = (
            Path(__file__).resolve().parents[3] / "examples/clients/cantilever-fea3d.json"
        ).read_bytes()
        document = json.loads(source)
        document["library"]["sections"].append(
            {
                **document["library"]["sections"][0],
                "id": "sec-unassigned-preserved",
                "name": "Explicit unassigned section retained for review",
            }
        )
        source = json.dumps(document).encode()
        branch_id = UUID(created["branch"]["branch_id"])
        models, identity = pipeline[0], pipeline[2][0]
        saved = models.save_draft(
            identity, project, branch_id, source, "frontend-fea3d-workspace-v1", None
        )
        published = models.publish(
            identity,
            project,
            branch_id,
            saved.draft.draft_id,
            source,
            "frontend-fea3d-workspace-v1",
            None,
            if_match=created["etag"],
            draft_etag=saved.etag,
        )
    original = pipeline[0].get_revision(pipeline[2][0], project, published.revision.revision_id)
    section = original.canonical_model.sections[0].id
    spec = {
        "joint_policy": "shared-node-rigid",
        "dimension": dimension,
        "prefix": "building",
        "length_unit": "m",
        "spans_x": [4.0, 5.0, 6.0],
        "spans_y": [7.0] if dimension == 3 else [],
        "storey_heights": [3.0, 4.0],
        "origin": [100.0, 0.0, 0.0],
        "beam_section_id": section,
        "column_section_id": section,
        "parameter_source": "Explicit synthetic test geometry and fixed bases",
    }
    dofs = ["UX", "UY", "RZ"] if dimension == 2 else ["UX", "UY", "UZ", "RX", "RY", "RZ"]
    supports = [
        {
            "op": "SetSupport",
            "node_id": f"building:n:{i}:{j}:0",
            "expected": None,
            "support": {"node_id": f"building:n:{i}:{j}:0", "fixed_dofs": dofs},
        }
        for i in range(4)
        for j in range(1 if dimension == 2 else 2)
    ]
    route = prefix + f"/branches/{published.branch.branch_id}/model-proposals"
    request = {
        "base_revision_id": str(published.revision.revision_id),
        "expected_head_etag": published.etag,
        "template": spec,
        "commands": supports,
    }
    response = http[0].post(route, headers=http[1][0], json=request)
    assert response.status_code == 201, response.text
    proposal = response.json()
    count_nodes, count_frames = (12, 14) if dimension == 2 else (24, 36)
    assert len(proposal["candidate"]["nodes"]) == len(original.canonical_model.nodes) + count_nodes
    assert (
        len(proposal["candidate"]["elements"])
        == len(original.canonical_model.elements) + count_frames
    )
    applied = apply(http, prefix, proposal, key="template-initial")
    assert applied.status_code == 200, applied.text
    first = applied.json()
    updated_spec = {**spec, "storey_heights": [3.5, 4.0]}
    updated_request = {
        "base_revision_id": first["revision"]["revision_id"],
        "expected_head_etag": first["etag"],
        "template": updated_spec,
    }
    updated = http[0].post(route, headers=http[1][0], json=updated_request)
    assert updated.status_code == 201, updated.text
    applied_update = apply(http, prefix, updated.json(), key="template-update")
    assert applied_update.status_code == 200, applied_update.text
    result = pipeline[0].get_revision(
        pipeline[2][0], project, UUID(applied_update.json()["revision"]["revision_id"])
    )
    assert result.library_snapshot == original.library_snapshot
    assert result.canonical_model.materials == original.canonical_model.materials
    assert result.canonical_model.loads == original.canonical_model.loads
    assert (
        published.revision.source_hash
        == pipeline[0]
        .get_revision(pipeline[2][0], project, published.revision.revision_id)
        .metadata.source_hash
    )
    if dimension == 3:
        assert result.library_snapshot and len(result.library_snapshot["sections"]) > 1
    (tmp_path / f"template-acceptance-{dimension}.json").write_text(
        json.dumps(
            {
                "dimension": dimension,
                "generated_nodes": count_nodes,
                "generated_frames": count_frames,
                "initial_revision": first["revision"]["revision_id"],
                "updated_revision": applied_update.json()["revision"]["revision_id"],
                "library_preserved": True,
                "source_revision_unchanged": True,
            }
        ),
        encoding="utf-8",
    )
