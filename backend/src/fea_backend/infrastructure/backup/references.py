"""Stream and validate current immutable references inside the maintenance snapshot.


Only structural/domain validation occurs: no numerical engine is loaded or executed.
Logical store IDs and immutable payloads survive relocation; identity tables and
runtime advertisements are intentionally outside this digest because restore rotates them.
"""

import hashlib

from fea_backend.domain.direct_history_task import FrozenDirectTask, DirectTaskOutput
from fea_backend.domain.direct_diagnostics import DirectJobDiagnostic
from fea_backend.domain.material_static_diagnostics import MaterialStaticJobDiagnostic
from fea_backend.domain.axial_diagnostics import AxialJobDiagnostic
from fea_backend.domain.pdelta_diagnostics import PDeltaJobDiagnostic
import json
from collections.abc import Iterator, Mapping
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import Connection, text

from fea_backend.application.analysis_plans.planner import plan_hash
from fea_backend.domain.contracts import AnalysisPlan
from fea_backend.domain.execution import (
    PublishedModalResult,
    PublishedResult,
    parse_published_result,
)
from fea_backend.domain.exports import ExportOutput, FrozenExport
from fea_backend.domain.history_task import FrozenHistoryTask, HistoryTaskOutput
from fea_backend.domain.pdelta_task import FrozenPDeltaTask, PDeltaTaskOutput
from fea_backend.domain.material_static_task import FrozenMaterialStaticTask, MaterialStaticTaskOutput
from fea_backend.domain.unilateral_task import FrozenAxialTask, AxialTaskOutput
from fea_backend.domain.serialization import contract_hash
from fea_backend.domain.lifecycle import BackupReferences
from fea_backend.domain.spectrum_exports import FrozenSpectrumExport, SpectrumExportOutput
from fea_backend.domain.spectrum_output import SpectrumTaskOutput
from fea_backend.domain.spectrum_task import FrozenSpectrumTask
from fea_backend.domain.spectrum_waiting import FrozenSpectrumDependency
from fea_backend.errors import BackendError


def inventory(conn: Connection, store_id: str, *, code: str) -> BackupReferences:
    digest = hashlib.sha256()
    counts = dict(
        revisions=0,
        plans=0,
        jobs=0,
        results=0,
        indexed_results=0,
        mesh_plans=0,
        export_jobs=0,
        export_outputs=0,
    )

    def fail() -> None:
        raise BackendError(code, "Retained lifecycle reference is inconsistent")

    def rows(table: str, columns: str) -> Iterator[Mapping[str, Any]]:
        # Table/column lists below are internal constants, never caller input.
        result = conn.execute(
            text(f"SELECT {columns} FROM fea.{table} ORDER BY id"),
            execution_options={"stream_results": True, "yield_per": 100},
        )
        try:
            for row in result.mappings():
                digest.update(
                    json.dumps(
                        [table, dict(row)],
                        sort_keys=True,
                        default=str,
                        allow_nan=False,
                        separators=(",", ":"),
                    ).encode()
                )
                digest.update(b"\n")
                yield dict(row)
        finally:
            result.close()

    def artifact(
        ref: Any, owner: Mapping[str, Any], kind: str, *, job: UUID | None = None
    ) -> Mapping[str, Any]:
        row = (
            conn.execute(text("SELECT * FROM fea.artifacts WHERE id=:id"), {"id": ref.artifact_id})
            .mappings()
            .one_or_none()
        )
        if (
            row is None
            or row["tenant_id"] != owner["tenant_id"]
            or row["project_id"] != owner["project_id"]
            or row["store_id"] != store_id
            or row["kind"] != kind
            or row["state"] not in {"published", "corrupt"}
            or row["checksum"] != ref.checksum
            or row["byte_length"] != ref.byte_length
            or row["revision_id"] != owner["revision_id"]
            or (job is not None and row["job_id"] != job)
            or (hasattr(ref, "media_type") and row["media_type"] != ref.media_type)
        ):
            fail()
        assert row is not None
        return dict(row)

    try:
        if conn.scalar(
            text("""SELECT EXISTS(SELECT 1 FROM fea.model_revisions
            WHERE content_hash <> 'sha256:' || encode(sha256(canonical_bytes),'hex')
               OR source_hash <> 'sha256:' || encode(sha256(source_bytes),'hex'))""")
        ):
            fail()
        for _ in rows("model_revisions", "id,tenant_id,project_id,content_hash,source_hash"):
            counts["revisions"] += 1
        for row in rows("analysis_plans", "id,tenant_id,project_id,revision_id,plan_hash,payload"):
            counts["plans"] += 1
            plan = AnalysisPlan.model_validate(row["payload"])
            if (
                plan.plan_id != row["id"]
                or plan.plan_hash != row["plan_hash"]
                or plan_hash(plan) != plan.plan_hash
            ):
                fail()
            if plan.execution is not None and plan.execution.mesh is not None:
                mesh = plan.execution.mesh
                artifact(mesh, row, "input")
                if mesh.source_revision_hash != plan.revision_hash:
                    fail()
                counts["mesh_plans"] += 1
        for row in rows(
            "result_sets",
            "id,tenant_id,project_id,job_id,revision_id,plan_id,attempt_id,manifest_id,fields_id,raw_id,payload",
        ):
            counts["results"] += 1
            value = parse_published_result(row["payload"])
            if (
                value.result_id,
                value.job_id,
                value.revision_id,
                value.plan_id,
                value.attempt_id,
            ) != (row["id"], row["job_id"], row["revision_id"], row["plan_id"], row["attempt_id"]):
                fail()
            for ref, field, kind in (
                (value.manifest_artifact, "manifest_id", "result_manifest"),
                (value.fields_artifact, "fields_id", "result_field"),
                (value.raw_artifact, "raw_id", "diagnostic"),
            ):
                checked = artifact(ref, row, kind, job=value.job_id)
                if ref.artifact_id != row[field] or checked["attempt_id"] != value.attempt_id:
                    fail()
            if value.header.fields_index is not None:
                counts["indexed_results"] += 1
        diagnostic_columns = ",task_diagnostic,error_code" if conn.scalar(text(
            "SELECT EXISTS(SELECT 1 FROM information_schema.columns WHERE table_schema='fea' "
            "AND table_name='analysis_jobs' AND column_name='task_diagnostic')")) else ""
        for row in rows(
            "analysis_jobs",
            "id,tenant_id,project_id,revision_id,plan_id,plan_hash,kind,state,task_payload,task_output,key_hash,request_hash,identity,reserved_ms,spent_ms,fencing_token,attempt_count,event_sequence,active_attempt_id,source_result_id,source_job_id,dependency_payload" + diagnostic_columns,
        ):
            counts["jobs"] += 1
            if row.get("task_diagnostic") is not None and row["kind"] not in {"direct_history", "p_delta", "unilateral_axial", "material_static"}:
                fail()
            if row["kind"] == "analysis":
                if row["task_payload"] is not None or row["task_output"] is not None:
                    fail()
                continue
            if row["kind"] == "response_spectrum" and row["dependency_payload"] is not None:
                pending = FrozenSpectrumDependency.model_validate(row["dependency_payload"])
                parent_job = (
                    conn.execute(
                        text("SELECT * FROM fea.analysis_jobs WHERE id=:id"),
                        {"id": pending.source_job_id},
                    )
                    .mappings()
                    .one_or_none()
                )
                if (
                    parent_job is None
                    or parent_job["kind"] != "analysis"
                    or row["source_job_id"] != pending.source_job_id
                    or pending.source_plan_hash != row["plan_hash"]
                    or any(
                        parent_job[k] != row[k]
                        for k in ("tenant_id", "project_id", "revision_id", "plan_id", "plan_hash")
                    )
                ):
                    fail()
                if row["task_payload"] is None:
                    if (
                        row["task_output"] is not None
                        or row["source_result_id"] is not None
                        or row["state"] == "succeeded"
                    ):
                        fail()
                    continue
                bound = FrozenSpectrumTask.model_validate(row["task_payload"])
                if (
                    bound.query != pending.query
                    or bound.wall_time_seconds != pending.wall_time_seconds
                    or bound.memory_mib != pending.memory_mib
                ):
                    fail()
            if row["kind"] == "direct_history":
                task = FrozenDirectTask.model_validate(row["task_payload"])
                plan_row = conn.execute(text("SELECT * FROM fea.analysis_plans WHERE id=:id"),
                    {"id": row["plan_id"]}).mappings().one_or_none()
                if (plan_row is None or task.source_plan_id != row["plan_id"]
                        or task.source_plan_hash != row["plan_hash"] or task.revision_id != row["revision_id"]
                        or any(plan_row[k] != row[k] for k in ("tenant_id", "project_id", "revision_id", "plan_hash"))
                        or task.compiled_hash != plan_row["payload"]["execution"]["compiled_hash"]
                        or row["source_result_id"] is not None or row["source_job_id"] is not None
                        or row["dependency_payload"] is not None
                        or (row["state"] == "succeeded") != (row["task_output"] is not None)):
                    fail()
                if row.get("task_diagnostic") is not None:
                    diagnostic = DirectJobDiagnostic.model_validate(row["task_diagnostic"])
                    report = diagnostic.report
                    grid = task.definition.settings.grid
                    if (row["state"] != "failed" or row["task_output"] is not None
                            or report.task_hash != contract_hash(task) or report.revision_id != task.revision_id
                            or report.compiled_hash != task.compiled_hash or report.runtime_source_hash != task.runtime_source_hash
                            or report.diagnostic.error_code != row["error_code"] or report.diagnostic.failed_step > grid.steps
                            or report.diagnostic.failed_time != report.diagnostic.failed_step * grid.dt
                            or len(report.diagnostic.iterations) > task.definition.settings.newton.max_iterations
                            or not conn.scalar(text("SELECT EXISTS(SELECT 1 FROM fea.job_attempts WHERE id=:attempt AND job_id=:job "
                                "AND tenant_id=:tenant AND project_id=:project AND state='failed' AND fencing_token=:fence)"),
                                dict(attempt=diagnostic.attempt_id, job=row["id"], tenant=row["tenant_id"], project=row["project_id"], fence=row["fencing_token"]))):
                        fail()
                if row["task_output"] is not None:
                    output = DirectTaskOutput.model_validate(row["task_output"])
                    checked = artifact(output.artifact, row, "result_manifest", job=row["id"])
                    if output.task_hash != contract_hash(task) or not conn.scalar(text(
                        "SELECT EXISTS(SELECT 1 FROM fea.job_attempts WHERE id=:attempt AND job_id=:job "
                        "AND state='succeeded' AND fencing_token=:fence)"), dict(
                            attempt=checked["attempt_id"], job=row["id"], fence=row["fencing_token"])):
                        fail()
                continue
            if row["kind"] == "material_static":
                task = FrozenMaterialStaticTask.model_validate(row["task_payload"])
                plan_row = conn.execute(text("SELECT * FROM fea.analysis_plans WHERE id=:id"),
                    {"id": row["plan_id"]}).mappings().one_or_none()
                if (plan_row is None or task.source_plan_id != row["plan_id"]
                        or task.source_plan_hash != row["plan_hash"] or task.revision_id != row["revision_id"]
                        or any(plan_row[k] != row[k] for k in ("tenant_id", "project_id", "revision_id", "plan_hash"))
                        or task.compiled_hash != plan_row["payload"]["execution"]["compiled_hash"]
                        or row["source_result_id"] is not None or row["source_job_id"] is not None
                        or row["dependency_payload"] is not None
                        or (row["state"] == "succeeded") != (row["task_output"] is not None)):
                    fail()
                if row.get("task_diagnostic") is not None:
                    diagnostic = MaterialStaticJobDiagnostic.model_validate(row["task_diagnostic"])
                    if (row["state"] != "failed" or row["task_output"] is not None
                            or not diagnostic.report.matches(task, row["error_code"])
                            or not conn.scalar(text("SELECT EXISTS(SELECT 1 FROM fea.job_attempts WHERE id=:attempt AND job_id=:job "
                                "AND tenant_id=:tenant AND project_id=:project AND state='failed' AND fencing_token=:fence)"),
                                dict(attempt=diagnostic.attempt_id, job=row["id"], tenant=row["tenant_id"], project=row["project_id"], fence=row["fencing_token"]))):
                        fail()
                if row["task_output"] is not None:
                    output = MaterialStaticTaskOutput.model_validate(row["task_output"])
                    checked = artifact(output.artifact, row, "result_manifest", job=row["id"])
                    if output.task_hash != contract_hash(task) or not conn.scalar(text(
                        "SELECT EXISTS(SELECT 1 FROM fea.job_attempts WHERE id=:attempt AND job_id=:job "
                        "AND state='succeeded' AND fencing_token=:fence)"), dict(
                            attempt=checked["attempt_id"], job=row["id"], fence=row["fencing_token"])):
                        fail()
                continue
            if row["kind"] == "unilateral_axial":
                task = FrozenAxialTask.model_validate(row["task_payload"])
                plan_row = conn.execute(text("SELECT * FROM fea.analysis_plans WHERE id=:id"),
                    {"id": row["plan_id"]}).mappings().one_or_none()
                if (plan_row is None or task.source_plan_id != row["plan_id"]
                        or task.source_plan_hash != row["plan_hash"] or task.revision_id != row["revision_id"]
                        or any(plan_row[k] != row[k] for k in ("tenant_id", "project_id", "revision_id", "plan_hash"))
                        or task.compiled_hash != plan_row["payload"]["execution"]["compiled_hash"]
                        or row["source_result_id"] is not None or row["source_job_id"] is not None
                        or row["dependency_payload"] is not None
                        or (row["state"] == "succeeded") != (row["task_output"] is not None)):
                    fail()
                if row.get("task_diagnostic") is not None:
                    diagnostic = AxialJobDiagnostic.model_validate(row["task_diagnostic"])
                    if (row["state"] != "failed" or row["task_output"] is not None
                            or not diagnostic.report.matches(task, row["error_code"])
                            or not conn.scalar(text("SELECT EXISTS(SELECT 1 FROM fea.job_attempts WHERE id=:attempt AND job_id=:job "
                                "AND tenant_id=:tenant AND project_id=:project AND state='failed' AND fencing_token=:fence)"),
                                dict(attempt=diagnostic.attempt_id, job=row["id"], tenant=row["tenant_id"], project=row["project_id"], fence=row["fencing_token"]))):
                        fail()
                if row["task_output"] is not None:
                    output = AxialTaskOutput.model_validate(row["task_output"])
                    checked = artifact(output.artifact, row, "result_manifest", job=row["id"])
                    if output.task_hash != contract_hash(task) or not conn.scalar(text(
                        "SELECT EXISTS(SELECT 1 FROM fea.job_attempts WHERE id=:attempt AND job_id=:job "
                        "AND state='succeeded' AND fencing_token=:fence)"), dict(
                            attempt=checked["attempt_id"], job=row["id"], fence=row["fencing_token"])):
                        fail()
                continue
            if row["kind"] == "p_delta":
                task = FrozenPDeltaTask.model_validate(row["task_payload"])
                plan_row = conn.execute(text("SELECT * FROM fea.analysis_plans WHERE id=:id"),
                    {"id": row["plan_id"]}).mappings().one_or_none()
                if (plan_row is None or task.source_plan_id != row["plan_id"]
                        or task.source_plan_hash != row["plan_hash"] or task.revision_id != row["revision_id"]
                        or any(plan_row[k] != row[k] for k in ("tenant_id", "project_id", "revision_id", "plan_hash"))
                        or task.compiled_hash != plan_row["payload"]["execution"]["compiled_hash"]
                        or row["source_result_id"] is not None or row["source_job_id"] is not None
                        or row["dependency_payload"] is not None
                        or (row["state"] == "succeeded") != (row["task_output"] is not None)):
                    fail()
                if row.get("task_diagnostic") is not None:
                    diagnostic = PDeltaJobDiagnostic.model_validate(row["task_diagnostic"])
                    if (row["state"] != "failed" or row["task_output"] is not None
                            or not diagnostic.report.matches(task, row["error_code"])
                            or not conn.scalar(text("SELECT EXISTS(SELECT 1 FROM fea.job_attempts WHERE id=:attempt AND job_id=:job "
                                "AND tenant_id=:tenant AND project_id=:project AND state='failed' AND fencing_token=:fence)"),
                                dict(attempt=diagnostic.attempt_id, job=row["id"], tenant=row["tenant_id"], project=row["project_id"], fence=row["fencing_token"]))):
                        fail()
                if row["task_output"] is not None:
                    output = PDeltaTaskOutput.model_validate(row["task_output"])
                    checked = artifact(output.artifact, row, "result_manifest", job=row["id"])
                    if (output.index is not None and tuple(c.case_id for c in output.index.cases) != task.settings.case_ids):
                        fail()
                    if output.task_hash != contract_hash(task) or not conn.scalar(text(
                        "SELECT EXISTS(SELECT 1 FROM fea.job_attempts WHERE id=:attempt AND job_id=:job "
                        "AND state='succeeded' AND fencing_token=:fence)"), dict(
                            attempt=checked["attempt_id"], job=row["id"], fence=row["fencing_token"])):
                        fail()
                continue
            if row["kind"] == "modal_history":
                history = FrozenHistoryTask.model_validate(row["task_payload"])
                source_row = conn.execute(text("SELECT * FROM fea.result_sets WHERE id=:id"),
                    {"id": history.source_result_id}).mappings().one_or_none()
                if source_row is None:
                    fail()
                assert source_row is not None
                parent = parse_published_result(source_row["payload"])
                if (
                    not isinstance(parent, PublishedModalResult)
                    or row["source_result_id"] != history.source_result_id
                    or row["source_job_id"] is not None or row["dependency_payload"] is not None
                    or any(row[k] != source_row[k] for k in ("tenant_id", "project_id", "revision_id", "plan_id"))
                    or parent.manifest_artifact.checksum != history.source_manifest_checksum
                    or parent.raw_artifact.checksum != history.source_raw_checksum
                    or (row["state"] == "succeeded") != (row["task_output"] is not None)
                ):
                    fail()
                if row["task_output"] is not None:
                    history_output = HistoryTaskOutput.model_validate(row["task_output"])
                    checked = artifact(history_output.artifact, row, "result_manifest", job=row["id"])
                    if history_output.task_hash != contract_hash(history) or not conn.scalar(text(
                        "SELECT EXISTS(SELECT 1 FROM fea.job_attempts WHERE id=:attempt AND job_id=:job "
                        "AND state='succeeded' AND fencing_token=:fence)"), dict(
                            attempt=checked["attempt_id"], job=row["id"], fence=row["fencing_token"])):
                        fail()
                continue
            if row["kind"] == "response_spectrum":
                spectrum = FrozenSpectrumTask.model_validate(row["task_payload"])
                source_row = (
                    conn.execute(
                        text("SELECT * FROM fea.result_sets WHERE id=:id"),
                        {"id": spectrum.source_result_id},
                    )
                    .mappings()
                    .one_or_none()
                )
                if source_row is None or (
                    (row["state"] == "succeeded") != (row["task_output"] is not None)
                ):
                    fail()
                assert source_row is not None
                parent = parse_published_result(source_row["payload"])
                relational_parent = conn.scalar(
                    text("SELECT source_result_id FROM fea.analysis_jobs WHERE id=:id"),
                    {"id": row["id"]},
                )
                if (
                    not isinstance(parent, PublishedModalResult)
                    or relational_parent != spectrum.source_result_id
                    or (
                        row["dependency_payload"] is not None
                        and parent.job_id != row["source_job_id"]
                    )
                    or source_row["tenant_id"] != row["tenant_id"]
                    or source_row["project_id"] != row["project_id"]
                    or parent.revision_id != row["revision_id"]
                    or parent.plan_id != row["plan_id"]
                    or parent.manifest_artifact.checksum != spectrum.source_manifest_checksum
                    or parent.raw_artifact.checksum != spectrum.source_raw_checksum
                ):
                    fail()
                if row["task_output"] is not None:
                    spectrum_output = SpectrumTaskOutput.model_validate(row["task_output"])
                    artifact(spectrum_output.artifact, row, "result_manifest", job=row["id"])
                continue
            if row["kind"] == "spectrum_export":
                counts["export_jobs"] += 1
                task = FrozenSpectrumExport.model_validate(row["task_payload"])
                source_job = (
                    conn.execute(
                        text("SELECT * FROM fea.analysis_jobs WHERE id=:id"),
                        {"id": task.source_job_id},
                    )
                    .mappings()
                    .one_or_none()
                )
                if (
                    source_job is None
                    or source_job["kind"] != "response_spectrum"
                    or source_job["state"] != "succeeded"
                ):
                    fail()
                assert source_job is not None
                if (
                    row["source_job_id"] != task.source_job_id
                    or row["source_result_id"] != task.source_result_id
                    or source_job["source_result_id"] != task.source_result_id
                    or any(
                        source_job[k] != row[k]
                        for k in ("tenant_id", "project_id", "revision_id", "plan_id", "plan_hash")
                    )
                    or source_job["task_payload"]
                    != task.source.source.source.model_dump(mode="json")
                    or source_job["task_output"]
                    != (
                        task.source.source.output.model_dump(mode="json")
                        if task.source.source.output
                        else None
                    )
                    or (row["state"] == "succeeded") != (row["task_output"] is not None)
                ):
                    fail()
                if row["task_output"] is not None:
                    csv_output = SpectrumExportOutput.model_validate(row["task_output"])
                    checked = artifact(csv_output.artifact, row, "result_export", job=row["id"])
                    if (
                        csv_output.conversion.export_job_id != row["id"]
                        or csv_output.conversion.export_attempt_id != checked["attempt_id"]
                        or csv_output.conversion.source_receipt_checksum
                        != task.request.expected_receipt_checksum
                    ):
                        fail()
                    if not conn.scalar(
                        text(
                            "SELECT EXISTS(SELECT 1 FROM fea.job_attempts WHERE id=:attempt "
                            "AND job_id=:job AND state='succeeded' AND fencing_token=:fence)"
                        ),
                        {
                            "attempt": checked["attempt_id"],
                            "job": row["id"],
                            "fence": row["fencing_token"],
                        },
                    ):
                        fail()
                    counts["export_outputs"] += 1
                continue
            if row["kind"] != "result_export":
                fail()
            counts["export_jobs"] += 1
            frozen = FrozenExport.model_validate(row["task_payload"])
            source = (
                conn.execute(
                    text("SELECT * FROM fea.result_sets WHERE id=:id"),
                    {"id": frozen.source_result_id},
                )
                .mappings()
                .one_or_none()
            )
            if (
                source is None
                or source["tenant_id"] != row["tenant_id"]
                or source["project_id"] != row["project_id"]
                or source["revision_id"] != row["revision_id"]
                or source["plan_id"] != row["plan_id"]
            ):
                fail()
            assert source is not None
            source_result = PublishedResult.model_validate(source["payload"])
            if source_result.manifest_artifact.checksum != frozen.source_manifest_checksum:
                fail()
            if (row["state"] == "succeeded") != (row["task_output"] is not None):
                fail()
            if row["task_output"] is not None:
                output = ExportOutput.model_validate(row["task_output"])
                checked = artifact(output.artifact, row, "result_export", job=row["id"])
                if not conn.scalar(
                    text("""SELECT EXISTS(SELECT 1 FROM fea.job_attempts
                    WHERE id=:attempt AND job_id=:job AND state='succeeded'
                    AND fencing_token=:fence)"""),
                    {
                        "attempt": checked["attempt_id"],
                        "job": row["id"],
                        "fence": row["fencing_token"],
                    },
                ):
                    fail()
                counts["export_outputs"] += 1
        for _ in rows(
            "artifacts",
            "id,tenant_id,project_id,revision_id,job_id,attempt_id,kind,state,storage_key,store_id,checksum,byte_length",
        ):
            pass
        return BackupReferences(**counts, checksum="sha256:" + digest.hexdigest())
    except (ValidationError, ValueError, TypeError, KeyError):
        raise BackendError(code, "Retained lifecycle payload is invalid") from None
