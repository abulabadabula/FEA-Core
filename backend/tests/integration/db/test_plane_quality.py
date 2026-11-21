"""Authorized immutable PostgreSQL revision -> portable plane data -> independent check."""

import json
from uuid import uuid4

import pytest

from fea_backend.domain.plane import PlaneSolveRequest, PlaneSolveResult
from fea_backend.errors import BackendError
from fea_backend.postprocessing.plane import check_plane
from fea_backend.solvers.native.plane import solve_plane
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import registry as registry
from tests.integration.db.test_native_plans import revision_bytes
from tests.integration.db.test_plane_loads import canonical
from tests.integration.db.test_preprocessing import pipeline as pipeline

pytestmark = pytest.mark.postgres


@pytest.mark.parametrize("topology", ["cst", "q4"])
@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
def test_authorized_frozen_revision_portable_quality_and_tamper_rejection(
    http, pipeline, admin_engine, tmp_path, topology, mode
):
    publication, _ = pipeline[4](canonical(topology, mode))
    revision = publication.revision.revision_id
    project = pipeline[3][0].project_id
    prefix = f"/api/v1/projects/{project}/revisions/{revision}"
    before = revision_bytes(admin_engine, revision)
    client, headers, _, _ = http
    detail = client.get(prefix, headers=headers[0])
    assert detail.status_code == 200
    compiled = client.post(prefix + "/compilation", json={}, headers=headers[0])
    assert compiled.status_code == 200
    request = PlaneSolveRequest.model_validate(
        dict(revision_id=str(revision), model=detail.json()["canonical_model"])
    )
    raw = PlaneSolveResult.model_validate_json(solve_plane(request).model_dump_json())
    assert raw.compiled_hash == compiled.json()["model"]["compiled_hash"]
    checked = check_plane(request, raw)
    assert checked.quality.status == "passed" and not checked.publication_ready
    forged = raw.model_dump(mode="json")
    forged["plane_elements"][0]["points"][0]["sigma_zz"] += 100.0
    rejected = check_plane(request, PlaneSolveResult.model_validate(forged))
    assert rejected.quality.status == "failed"
    assert rejected.result_checksum != checked.result_checksum
    other_request = request.model_copy(update={"revision_id": uuid4()})
    with pytest.raises(BackendError) as binding:
        check_plane(other_request, raw)
    assert binding.value.code == "RESULT_BINDING_INVALID"
    foreign = prefix.replace(str(project), str(pipeline[3][1].project_id))
    assert client.get(foreign, headers=headers[1]).status_code == 404
    assert client.get(prefix).status_code == 401
    assert revision_bytes(admin_engine, revision) == before
    (tmp_path / f"plane-quality-{topology}-{mode}.json").write_text(
        json.dumps(
            dict(
                topology=topology,
                mode=mode,
                revision_hash=raw.revision_hash,
                compiled_hash=raw.compiled_hash,
                request_hash=raw.request_hash,
                passed_checksum=checked.result_checksum,
                tampered_checksum=rejected.result_checksum,
                quality="passed",
                tampered_quality="failed",
                revision_unchanged=True,
                foreign_revision_rejected=True,
                production_publication=False,
            ),
            indent=2,
        ),
        encoding="utf-8",
    )
