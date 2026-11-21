"""Authorized frozen mixed revisions -> portable recovery and independent offline check."""

import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from fea_backend.api.app import create_app
from fea_backend.config import Settings
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.plane import PlaneCheckSettings, PlaneSolveRequest, PlaneSolveResult
from fea_backend.errors import BackendError
from fea_backend.postprocessing.plane import check_plane
from fea_backend.solvers.native.plane import solve_plane
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import registry as registry
from tests.integration.db.test_native_plans import revision_bytes
from tests.integration.db.test_preprocessing import pipeline as pipeline
from tests.numerical.plane2d.test_mixed_quality import parallel
from tests.numerical.plane2d.test_production import plan_input

pytestmark = pytest.mark.postgres


@pytest.mark.parametrize(
    "topology,mode,kind",
    [
        ("cst", "plane-stress", "frame2d"),
        ("q4", "plane-strain", "frame2d"),
        ("cst", "plane-strain", "truss2d"),
        ("q4", "plane-stress", "truss2d"),
    ],
)
def test_real_frozen_mixed_revision_recovery_check_and_verified_engine_selection(
    http, pipeline, admin_engine, app_url, tmp_path, topology, mode, kind
):
    document = CanonicalModel.model_validate(parallel(topology, mode, kind)["model"]).model_dump(
        mode="json"
    )
    publication, _ = pipeline[4](document)
    revision = publication.revision.revision_id
    project = pipeline[3][0].project_id
    prefix = f"/api/v1/projects/{project}/revisions/{revision}"
    client, headers, _, _ = http
    before = revision_bytes(admin_engine, revision)
    detail = client.get(prefix, headers=headers[0])
    assert detail.status_code == 200
    compiled = client.post(prefix + "/compilation", headers=headers[0], json={})
    assert compiled.status_code == 200, compiled.text
    request = PlaneSolveRequest.model_validate(
        dict(model=detail.json()["canonical_model"], revision_id=str(revision), member_stations=5)
    )
    raw = PlaneSolveResult.model_validate_json(solve_plane(request).model_dump_json())
    settings = PlaneCheckSettings(allow_mixed=True)
    checked = check_plane(request, raw, settings)
    assert checked.quality.status == "passed" and not checked.publication_ready
    assert raw.compiled_hash == compiled.json()["model"]["compiled_hash"]
    assert len(raw.members) == 1 and len(raw.members[0].cases[0].samples) == 5
    forged = raw.model_dump(mode="json")
    forged["members"][0]["cases"][0]["end_actions"][0] += 1
    rejected = check_plane(request, PlaneSolveResult.model_validate(forged), settings)
    assert rejected.quality.status == "failed"
    with pytest.raises(BackendError) as error:
        check_plane(request.model_copy(update={"revision_id": uuid4()}), raw, settings)
    assert error.value.code == "RESULT_BINDING_INVALID"
    assert client.get(prefix, headers=headers[2]).status_code == 404
    assert client.get(prefix).status_code == 401
    app = create_app(
        Settings(
            database_url=app_url,
            solver_allowlist=("native-2d", "native-plane-2d", "native-3d"),
            data_dir=tmp_path / "all-engines",
        )
    )
    with TestClient(app, base_url="http://127.0.0.1") as all_engines:
        preview = all_engines.post(
            prefix + "/analysis-plan-preview",
            headers=headers[0],
            json=plan_input(
                outputs=("nodal_translation", "member_force", "plane_stress")
            ).model_dump(mode="json"),
        )
        for engine in ("native-2d", "native-3d"):
            selected = plan_input(
                outputs=("nodal_translation", "member_force", "plane_stress")
            ).model_dump(mode="json")
            selected["solver"]["allowed_engines"] = [engine]
            unsupported = all_engines.post(
                prefix + "/analysis-plan-preview", headers=headers[0], json=selected
            )
            assert (
                unsupported.status_code == 200
                and unsupported.json()["code"] == "SOLVER_CAPABILITY_UNSUPPORTED"
            ), unsupported.text
    assert preview.status_code == 200 and preview.json()["code"] == "PLAN_PREVIEW_READY", (
        preview.text
    )
    assert preview.json()["plan"]["execution"]["rule_id"] == "native-mixed-plane-linear/1"
    assert revision_bytes(admin_engine, revision) == before
    (tmp_path / f"plane-mixed-{topology}-{mode}-{kind}.json").write_text(
        json.dumps(
            dict(
                topology=topology,
                mode=mode,
                member_kind=kind,
                revision_id=str(revision),
                request_hash=raw.request_hash,
                revision_hash=raw.revision_hash,
                compiled_hash=raw.compiled_hash,
                checked_checksum=checked.result_checksum,
                tampered_checksum=rejected.result_checksum,
                quality=checked.quality.status,
                tampered_quality=rejected.quality.status,
                member_samples=len(raw.members[0].cases[0].samples),
                immutable_revision_unchanged=True,
                unauthorized_rejected=True,
                foreign_tenant_rejected=True,
                production_mixed_enabled=True,
            ),
            indent=2,
        ),
        encoding="utf-8",
    )
