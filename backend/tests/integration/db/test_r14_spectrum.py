"""One real saved modal -> authorized artifact -> isolated spectrum profile."""

from uuid import UUID

import pytest
from sqlalchemy import update

from fea_backend.application.result_queries.modal import ModalQueries
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import AnalysisPlan
from fea_backend.domain.execution import ProcessLimits, PublishedModalResult
from fea_backend.domain.modal import ModalReferenceQuery
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.spectrum_dependency import SpectrumDependencyQuery
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.mappings import MembershipRow
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from fea_backend.workers.runner.spectrum import execute_saved_spectrum
from tests.evidence import completion_evidence
from tests.integration.db.test_r11_modal import http as http
from tests.integration.db.test_r11_modal import jobs as jobs
from tests.integration.db.test_r11_modal import modal_store as modal_store
from tests.integration.db.test_r11_modal import pipeline as pipeline
from tests.integration.db.test_r11_modal import registry as registry
from tests.integration.db.test_r11_modal import submit
from tests.numerical.native3d.test_spectrum_quality import spectrum

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def test_saved_parent_http_and_isolated_spectrum(http, pipeline, admin_engine, tmp_path):
    client, headers, worker, app = http
    prefix, revision, payload, _ = submit(http, pipeline)
    parent = worker.tick()
    assert isinstance(parent, PublishedModalResult), parent
    plan = AnalysisPlan.model_validate(payload)
    frozen = plan.execution.modal
    meta = parent.header.normalization
    query = SpectrumDependencyQuery(
        settings=spectrum(),
        modal=ModalReferenceQuery(
            revision_id=UUID(revision),
            input=frozen.analysis,
            input_hash=meta.quality.input_hash,
            mass_hash=frozen.mass_hash,
            dependency_hash=frozen.modal_dependency_hash,
            compiled_hash=meta.compiled_hash,
            mesh_hash=None,
            implementation_hash=meta.implementation_hash,
        ),
    )
    url = prefix + f"/results/{parent.result_id}/spectrum-dependency"
    response = client.post(url, headers=headers[0], json=query.model_dump(mode="json"))
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.json()["raw_artifact_id"] == str(parent.raw_artifact.artifact_id)
    assert (
        client.post(url, headers=headers[2], json=query.model_dump(mode="json")).status_code == 404
    )
    model = compile_model(
        CanonicalModel.model_validate(benchmark_model()),
        CompileRequest(
            revision_id=UUID(revision),
            revision_hash=plan.revision_hash,
            settings=plan.execution.settings.compiler,
        ),
    ).model
    assert model is not None
    queries = ModalQueries(app.state.results, app.state.artifacts)
    limits = ProcessLimits(wall_seconds=60, cpu_seconds=60, memory_mib=512)
    value, measurements = execute_saved_spectrum(
        queries,
        pipeline[2][0],
        pipeline[3][0].project_id,
        parent.result_id,
        query,
        model,
        limits,
        tmp_path / "spectrum",
    )
    actual = next(
        v
        for c, v in zip(value.raw.result.channels, value.raw.result.peaks, strict=True)
        if (c.field, c.component) == ("support_resultant", "FY")
    )
    assert actual == pytest.approx(2000)
    evidence = completion_evidence("R14")
    (evidence / "verified-spectrum.json").write_text(value.model_dump_json(indent=2))
    (evidence / "measurements.json").write_text(measurements.model_dump_json(indent=2))
    with admin_engine.begin() as conn:
        conn.execute(
            update(MembershipRow)
            .where(
                MembershipRow.tenant_id == pipeline[3][0].tenant_id,
                MembershipRow.user_id == pipeline[3][0].principal_id,
            )
            .values(active=False)
        )
    with pytest.raises(BackendError):
        execute_saved_spectrum(
            queries,
            pipeline[2][0],
            pipeline[3][0].project_id,
            parent.result_id,
            query,
            model,
            limits,
            tmp_path / "revoked",
        )
    assert not (tmp_path / "revoked").exists()
