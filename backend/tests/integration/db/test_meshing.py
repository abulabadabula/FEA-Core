"""Real immutable revision mesh inputs, private storage, RLS and numerical source mapping."""

import json
from uuid import UUID

import pytest
from sqlalchemy import func, select, update

from fea_backend.domain.execution import PublishedResult
from fea_backend.domain.mesh import AnalysisMesh
from fea_backend.domain.models import CanonicalModel
from fea_backend.infrastructure.db.mappings import ArtifactRow, MembershipRow
from fea_backend.sdk import FEAClient
from fea_backend.solvers.native.plane_mixed_verification import benchmark_mixed
from fea_backend.solvers.native.plane_verification import benchmark_model
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_native_plans import revision_bytes
from tests.integration.db.test_plane_production import http as http
from tests.integration.db.test_plane_production import registry as registry
from tests.integration.db.test_preprocessing import pipeline as pipeline
from tests.numerical.meshing.test_explicit import grid
from tests.numerical.plane2d.test_production import plan_input

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def count_inputs(engine, revision):
    with engine.connect() as conn:
        return conn.scalar(
            select(func.count())
            .select_from(ArtifactRow)
            .where(ArtifactRow.revision_id == UUID(revision), ArtifactRow.kind == "input")
        )


@pytest.mark.parametrize(
    "topology,mode,kind",
    [
        ("cst", "plane-stress", ""),
        ("q4", "plane-strain", ""),
        ("cst", "plane-stress", "frame2d"),
        ("q4", "plane-strain", "truss2d"),
    ],
)
def test_real_mesh_input_publication_and_matching_numerical_source_maps(
    http, pipeline, admin_engine, tmp_path, topology, mode, kind
):
    client, headers, worker, _ = http
    value = benchmark_mixed(topology, mode, kind) if kind else benchmark_model(topology, mode)
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(value).model_dump(mode="json")
    )
    rev = prefix + f"/revisions/{revision}"
    before = revision_bytes(admin_engine, revision)
    caps = client.get(rev + "/mesh-capabilities", headers=headers[0])
    assert (
        caps.status_code == 200
        and caps.json()["automatic_generation"]
        and not caps.json()["generation_boundary_members"]
        and not caps.json()["automatic_node_merging"]
    )
    assert count_inputs(admin_engine, revision) == 0
    with FEAClient(
        "http://127.0.0.1",
        headers[0]["Authorization"].split(" ", 1)[1],
        transport=client._transport,
    ) as sdk:
        validated = sdk.validate_mesh(pipeline[3][0].project_id, UUID(revision))
        assert validated.mesh is not None and validated.quality.passed
        assert count_inputs(admin_engine, revision) == 0
        published = sdk.publish_mesh(pipeline[3][0].project_id, UUID(revision))
    assert published.artifact.state == "published" and published.artifact.kind == "input"
    downloaded = client.get(
        prefix + f"/artifacts/{published.artifact.artifact_id}/download", headers=headers[0]
    )
    assert downloaded.status_code == 200, downloaded.text
    mesh = AnalysisMesh.model_validate_json(downloaded.content)
    assert mesh == validated.mesh and mesh.mesh_hash == published.mesh_hash
    assert mesh.revision_id == UUID(revision)
    second = client.post(rev + "/meshes", headers=headers[0], json={})
    assert second.status_code == 201, second.text
    assert second.json()["mesh_hash"] == published.mesh_hash and second.json()["artifact"][
        "artifact_id"
    ] != str(published.artifact.artifact_id)
    assert count_inputs(admin_engine, revision) == 2
    assert client.post(rev + "/meshes", json={}).status_code == 401
    assert client.post(rev + "/meshes", headers=headers[2], json={}).status_code == 404
    assert (
        client.get(
            prefix + f"/artifacts/{published.artifact.artifact_id}/download", headers=headers[2]
        ).status_code
        == 404
    )
    outputs = ("nodal_translation", "support_force", "plane_stress") + (
        ("member_force",) if kind else ()
    )
    requested = plan_input(
        dict(compiler=mesh.compiler_settings.model_dump(mode="json"), postprocessing={}),
        outputs,
        cases=("case:1",),
    ).model_dump(mode="json")
    created = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=requested),
    )
    assert created.status_code == 201, created.text
    plan = created.json()["plan"]
    assert plan["execution"]["compiled_hash"] == mesh.compiled_hash
    submitted = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": f"mesh-{topology}-{mode}-{kind or 'pure'}"},
        json=dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"]),
    )
    assert submitted.status_code == 202, submitted.text
    numeric = worker.tick()
    assert isinstance(numeric, PublishedResult), numeric
    assert numeric.quality == "passed" and numeric.measurements.exit_code == 0
    response = client.post(
        prefix + f"/results/{numeric.result_id}/queries",
        headers=headers[0],
        json=dict(field="plane_stress", components=["SXX", "SZZ"]),
    )
    assert response.status_code == 200, response.text
    assert len(response.json()["rows"]) == (2 if topology == "cst" else 4)
    assert all(
        row["topology"] == ("plane3" if topology == "cst" else "plane4")
        for row in response.json()["rows"]
    )
    mapping = {m.source_entity_id: m for m in mesh.source_map if m.entity_kind == "element"}
    for row in response.json()["rows"]:
        assert row["analysis_entity_id"] in mapping[row["entity_id"]].analysis_entity_ids
        assert row["components"] == pytest.approx(
            [1200, 360 if mode == "plane-strain" else 0], abs=1e-7
        )
    assert revision_bytes(admin_engine, revision) == before
    (tmp_path / f"mesh-{topology}-{mode}-{kind or 'pure'}.json").write_text(
        json.dumps(
            dict(
                topology=topology,
                mode=mode,
                kind=kind,
                revision_id=revision,
                mesh_hash=mesh.mesh_hash,
                cache_key=mesh.cache_key,
                compiled_hash=mesh.compiled_hash,
                artifact_id=str(published.artifact.artifact_id),
                artifact_checksum=published.artifact.checksum,
                quality=mesh.quality.passed,
                node_count=len(mesh.nodes),
                element_count=len(mesh.elements),
                render_facets=len(mesh.render_facets),
                render_members=len(mesh.render_members),
                sdk_asgi=True,
                immutable_revision_unchanged=True,
                foreign_tenant_rejected=True,
                validation_read_only=True,
                duplicate_publish_same_content=True,
                result_id=str(numeric.result_id),
                plan_id=str(numeric.plan_id),
                attempt_id=str(numeric.attempt_id),
                child_exit_code=numeric.measurements.exit_code,
                matching_numerical_mapping=True,
                mesh_consumed_by_plan=False,
            ),
            indent=2,
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize("defect", ["hanging", "hole"])
def test_invalid_mesh_never_reserves_or_publishes_an_input_artifact(
    http, pipeline, admin_engine, defect
):
    client, headers, _, _ = http
    value = grid(3, 3, skip={(1, 1)}) if defect == "hole" else grid(2, 2)
    if defect == "hanging":
        value["elements"] = [e for e in value["elements"] if not e["id"].startswith("e:0:")]
        value["elements"].append(
            dict(
                id="left",
                kind="surface",
                formulation="plane-stress",
                section_id="s",
                node_ids=["n:0:0", "n:1:0", "n:1:2", "n:0:2"],
            )
        )
        value["nodes"] = [n for n in value["nodes"] if n["id"] != "n:0:1"]
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(value).model_dump(mode="json")
    )
    rev = prefix + f"/revisions/{revision}"
    validated = client.post(rev + "/mesh-validation", headers=headers[0], json={})
    assert (
        validated.status_code == 200
        and not validated.json()["quality"]["passed"]
        and validated.json()["mesh"] is None
    )
    published = client.post(rev + "/meshes", headers=headers[0], json={})
    assert published.status_code == 422 and published.json()["code"] == "MESH_INVALID"
    assert count_inputs(admin_engine, revision) == 0
    assert client.get(prefix + "/analysis-jobs", headers=headers[0]).json()["items"] == []


def test_revocation_after_staging_cannot_publish_mesh(http, pipeline, admin_engine, monkeypatch):
    client, headers, _, app = http
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(benchmark_model()).model_dump(mode="json")
    )
    service = app.state.artifacts
    original = service.verify_staged
    captured = []

    def revoke(*args, **kwargs):
        result = original(*args, **kwargs)
        captured.append(result.artifact_id)
        with admin_engine.begin() as conn:
            conn.execute(
                update(MembershipRow)
                .where(
                    MembershipRow.tenant_id == pipeline[3][0].tenant_id,
                    MembershipRow.user_id == pipeline[3][0].principal_id,
                )
                .values(role="viewer")
            )
        return result

    monkeypatch.setattr(service, "verify_staged", revoke)
    response = client.post(prefix + f"/revisions/{revision}/meshes", headers=headers[0], json={})
    assert response.status_code == 404 and response.json()["code"] == "RESOURCE_NOT_FOUND", (
        response.text
    )
    assert captured
    assert client.get(prefix + f"/artifacts/{captured[0]}", headers=headers[0]).status_code == 404
    with admin_engine.connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(ArtifactRow)
                .where(ArtifactRow.revision_id == UUID(revision), ArtifactRow.state == "published")
            )
            == 0
        )


def test_mesh_artifact_corruption_is_detected_by_private_download(http, pipeline):
    client, headers, _, app = http
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(benchmark_model()).model_dump(mode="json")
    )
    published = client.post(prefix + f"/revisions/{revision}/meshes", headers=headers[0], json={})
    assert published.status_code == 201, published.text
    artifact = UUID(published.json()["artifact"]["artifact_id"])
    with app.state.artifacts.work(pipeline[3][0]) as uow:
        record = uow.artifacts.get(artifact)
    path = app.state.artifacts.store.root / record.storage_key
    path.write_bytes(path.read_bytes() + b"\n")
    response = client.get(prefix + f"/artifacts/{artifact}/download", headers=headers[0])
    assert response.status_code == 503 and response.json()["code"] == "ARTIFACT_CORRUPT"
