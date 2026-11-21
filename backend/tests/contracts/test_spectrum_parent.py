"""Raw-parent integrity using actual checked child bytes; publication metadata is a fixture."""

from datetime import UTC, datetime
from uuid import UUID

import pytest

from fea_backend.application.result_queries.spectrum_parent import checked_parent_raw
from fea_backend.domain.contracts import ArtifactRef
from fea_backend.domain.execution import ProcessMeasurements, PublishedModalResult
from fea_backend.errors import BackendError
from fea_backend.workers.runner.numerical import validate_output
from tests.contracts.test_modal_pipeline import child_output as child_output
from tests.contracts.test_modal_pipeline import modal_plan as modal_plan


@pytest.fixture(scope="module")
def parent(child_output):
    context, directory = child_output
    header = validate_output(context, directory)

    def ref(name, i, checksum):
        return ArtifactRef(
            artifact_id=UUID(int=i),
            checksum=checksum,
            byte_length=(directory / name).stat().st_size,
            media_type="application/json",
        )

    raw = ref("raw.json", 10, header.manifest.raw_checksum)
    fields = ref("fields.bin", 11, header.fields_checksum)
    manifest = ref("header.json", 12, "sha256:" + "0" * 64)
    value = PublishedModalResult(
        result_id=context.result_id,
        tenant_id=UUID(int=20),
        project_id=UUID(int=21),
        job_id=UUID(int=22),
        attempt_id=context.attempt_id,
        revision_id=context.plan.revision_id,
        plan_id=context.plan.plan_id,
        fencing_token=1,
        header=header,
        manifest=header.manifest.model_copy(update={"artifacts": (fields, raw)}),
        manifest_artifact=manifest,
        fields_artifact=fields,
        raw_artifact=raw,
        measurements=ProcessMeasurements(
            pid=1,
            exit_code=0,
            elapsed_ms=0,
            cpu_ms=0,
            peak_memory_bytes=0,
            log_bytes=0,
            output_bytes=0,
            error_code=None,
        ),
        created_at=datetime.now(UTC),
    )
    return value, context.plan, (directory / "raw.json").read_bytes()


def test_exact_checked_raw_parent_is_preserved(parent):
    value, plan, data = parent
    raw = checked_parent_raw(value, plan, data)
    assert raw.input_hash == value.header.normalization.quality.input_hash


@pytest.mark.parametrize("change", ["bytes", "truncate", "plan", "attempt", "size", "payload"])
def test_foreign_or_corrupt_parent_never_reaches_child(parent, change):
    value, plan, data = parent
    if change == "bytes":
        data = data.replace(b'"modal"', b'"other"', 1)
    elif change == "truncate":
        data = data[:-1]
    elif change == "plan":
        plan = plan.model_copy(update={"plan_id": UUID(int=99)})
    elif change == "attempt":
        value = value.model_copy(update={"attempt_id": UUID(int=99)})
    elif change == "payload":
        plan = plan.model_copy(
            update={"request": plan.request.model_copy(update={"wall_time_seconds": 59.0})}
        )
    else:
        value = value.model_copy(
            update={
                "raw_artifact": value.raw_artifact.model_copy(update={"byte_length": len(data) + 1})
            }
        )
    with pytest.raises(BackendError):
        checked_parent_raw(value, plan, data)
