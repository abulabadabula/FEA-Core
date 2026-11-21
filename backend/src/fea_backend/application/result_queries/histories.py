"""Authorized modal-history admission and bounded signed sample reads; no HTTP solve."""

import json
import re
from uuid import UUID

from fea_backend.application.jobs.service import JobService
from fea_backend.application.result_queries.history_parent import review_history
from fea_backend.application.result_queries.modal import ModalQueries
from fea_backend.domain.history_task import (
    FrozenHistoryTask, HistoryDependencyQuery, HistoryReview, HistoryStatus, HistorySubmission,
    HistorySliceQuery, HistorySlicePage, HistoryMetadata,
)
from fea_backend.domain.jobs import JobOptions
from fea_backend.domain.history_chunks import HistoryChunk, HistorySample
from fea_backend.domain.history_index import HistoryStoredBlock
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.serialization import contract_hash, digest
from fea_backend.errors import BackendError
from fea_backend.postprocessing.history_chunks import history_chunks


class HistoryService:
    def __init__(self, jobs: JobService, modal: ModalQueries):
        self.jobs, self.modal = jobs, modal

    def review(self, identity: AuthenticatedIdentity, project: UUID, result: UUID,
               query: HistoryDependencyQuery) -> HistoryReview:
        return review_history(self.modal, identity, project, result, query)

    def submit(self, identity: AuthenticatedIdentity, project: UUID, result: UUID,
               body: HistorySubmission, key: str) -> HistoryStatus:
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        self.jobs.authorization.revalidate(identity, project, "model:read")
        if re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", key) is None:
            raise BackendError("IDEMPOTENCY_KEY_INVALID", "Opaque idempotency key required")
        parent = self.modal.get(identity, project, result)
        task = FrozenHistoryTask(
            source_result_id=result, source_manifest_checksum=parent.manifest_artifact.checksum,
            source_raw_checksum=parent.raw_artifact.checksum, query=body.query,
            wall_time_seconds=body.wall_time_seconds, memory_mib=body.memory_mib,
        )
        key_hash = digest(("modal-history:" + key).encode())
        request_hash = digest(json.dumps(dict(task=task.model_dump(mode="json"),
            review=body.expected_review_hash), sort_keys=True, separators=(",", ":")).encode())
        with self.jobs.work(scope) as uow:
            previous = uow.jobs.idempotent(key_hash, request_hash)
        if previous is not None:
            return self.status(identity, project, previous.job_id)
        review = self.review(identity, project, result, body.query)
        if review.review_hash != body.expected_review_hash:
            raise BackendError("HISTORY_REVIEW_CONFLICT", "Review history dependency/settings again")
        limits = self.jobs.plans.limits(scope.tenant_id)
        if body.wall_time_seconds > limits.wall_time_seconds or body.memory_mib > limits.memory_mib:
            raise BackendError("PLAN_LIMITS_CHANGED", "History resources exceed current policy")
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        self.jobs.authorization.revalidate(identity, project, "model:read")
        self.modal.verify_reference(identity, project, result, body.query.modal)
        with self.jobs.work(scope) as uow:
            plan = uow.plans.get(scope, parent.plan_id)
            job = uow.jobs.submit(plan, identity, key_hash, request_hash, JobOptions(max_attempts=1),
                                  self.jobs.policy, history=task)
            uow.commit()
        return self.status(identity, project, job.job_id)

    def status(self, identity: AuthenticatedIdentity, project: UUID, job: UUID) -> HistoryStatus:
        scope = self.jobs.authorization.revalidate(identity, project, "results:read")[1]
        with self.jobs.work(scope) as uow:
            value = uow.jobs.history_status(job)
        parent = self.modal.get(identity, project, value.source.source_result_id)
        if (parent.manifest_artifact.checksum != value.source.source_manifest_checksum
                or parent.raw_artifact.checksum != value.source.source_raw_checksum):
            raise BackendError("HISTORY_DEPENDENCY_INVALID", "History modal parent differs")
        return value

    def receipt(self, identity: AuthenticatedIdentity, project: UUID, job: UUID) -> dict:
        status = self.status(identity, project, job)
        if status.job.state != "succeeded" or status.output is None:
            raise BackendError("HISTORY_RESULT_NOT_READY", "History has no published result")
        ref = status.output.artifact
        if status.output.index is not None:
            window = status.output.index.receipt
            payload = self.modal.artifacts.read_history_range(identity, project, ref,
                offset=window.offset, length=window.length, checksum=window.checksum)
        else:
            payload = bytearray()
            with self.modal.artifacts.open_range(identity, project, ref.artifact_id) as (descriptor, chunks):
                if descriptor.reference() != ref:
                    raise BackendError("HISTORY_OUTPUT_INVALID", "History artifact descriptor differs")
                for chunk in chunks:
                    if len(payload) + len(chunk) > ref.byte_length:
                        raise BackendError("HISTORY_OUTPUT_INVALID", "History artifact length differs")
                    payload.extend(chunk)
            if len(payload) != ref.byte_length or digest(bytes(payload)) != ref.checksum:
                raise BackendError("HISTORY_OUTPUT_INVALID", "History artifact checksum differs")
        try:
            value = json.loads(payload)
            saved = value["result"]
            if (value["task_hash"] != contract_hash(status.source)
                    or value["kind"] != "modal_history"
                    or saved["modal_raw_hash"] != status.output.modal_raw_hash
                    or saved["modal_input_hash"] != status.source.query.modal.input_hash
                    or saved["settings_hash"] != contract_hash(status.source.query.settings)
                    or saved["history_quality"]["status"] != "passed"
                    or saved["modal_quality"]["status"] != "passed"):
                raise ValueError("History receipt binding differs")
            if status.output.index is not None and value.get("storage") != "fea-history-index/1":
                raise ValueError("History storage encoding differs")
        except (ValueError, KeyError, TypeError) as exc:
            raise BackendError("HISTORY_OUTPUT_INVALID", "Invalid history receipt") from exc
        self.modal.artifacts.reauthorize(identity, project, ref.artifact_id)
        self.status(identity, project, job)
        return saved

    def samples(self, identity: AuthenticatedIdentity, project: UUID, job: UUID,
                query: HistorySliceQuery) -> HistorySlicePage:
        saved = self.receipt(identity, project, job)
        result = saved["result"]
        status = self.status(identity, project, job)
        assert status.output is not None
        if status.output.index is not None:
            chunk = self._indexed_samples(identity, project, status, result, query)
        else:
            chunk = next(history_chunks(result, query.field, query.entity_indices,
                first_time_index=query.first_time_index, last_time_index=query.last_time_index,
                chunk_samples=query.limit), None)
        end = min(query.last_time_index, result["steps"][-1])
        following = chunk.samples[-1].time_index + 1 if chunk else end + 1
        page = HistorySlicePage(job_id=job, artifact_checksum=status.output.artifact.checksum,
            chunk=chunk, next_time_index=following if following <= end else None)
        if len(page.model_dump_json().encode()) > 2097152:
            raise BackendError("QUERY_TOO_LARGE", "History sample page exceeds response budget")
        return page

    def _indexed_samples(self, identity: AuthenticatedIdentity, project: UUID, status: HistoryStatus,
                         result: dict, query: HistorySliceQuery) -> HistoryChunk | None:
        assert status.output is not None and status.output.index is not None
        index = status.output.index
        dimension = len(result["channels"]) if query.field == "signed_responses" else len(
            self.modal.get(identity, project, status.source.source_result_id).header.dofs)
        if max(query.entity_indices) >= dimension:
            raise BackendError("HISTORY_FIELD_UNAVAILABLE", "History entity index unavailable")
        selected = [step for step in result["steps"]
                    if query.first_time_index <= step <= query.last_time_index][:query.limit]
        if not selected:
            return None
        first, last = selected[0], selected[-1]
        windows = [block for block in index.blocks if block.field == query.field
            and block.first_time_index <= last and block.last_time_index >= first
            and any(block.entity_start <= e < block.entity_start + block.entity_count for e in query.entity_indices)]
        if len(windows) > 64 or sum(w.length for w in windows) > 8388608:
            raise BackendError("QUERY_TOO_LARGE", "History query exceeds 64 blocks/8 MiB read budget")
        rows: dict[int, dict[int, float]] = {step: {} for step in selected}
        times: dict[int, float] = {}
        for window in windows:
            payload = self.modal.artifacts.read_history_range(identity, project, status.output.artifact,
                offset=window.offset, length=window.length, checksum=window.checksum)
            try:
                block = HistoryStoredBlock.model_validate_json(payload)
            except ValueError as exc:
                raise BackendError("HISTORY_OUTPUT_INVALID", "Invalid history block") from exc
            if (block.field != window.field or block.entity_start != window.entity_start
                    or len(block.values[0]) != window.entity_count or len(block.values) != window.sample_count
                    or block.time_indices[0] != window.first_time_index
                    or block.time_indices[-1] != window.last_time_index):
                raise BackendError("HISTORY_OUTPUT_INVALID", "History block/index binding differs")
            for step, time, values in zip(block.time_indices, block.times_s, block.values, strict=True):
                if step not in rows:
                    continue
                if time != step * status.source.query.settings.grid.dt or (step in times and times[step] != time):
                    raise BackendError("HISTORY_OUTPUT_INVALID", "History block time differs")
                times[step] = time
                for entity in query.entity_indices:
                    if window.entity_start <= entity < window.entity_start + window.entity_count:
                        if entity in rows[step]:
                            raise BackendError("HISTORY_OUTPUT_INVALID", "Duplicate history response tile")
                        rows[step][entity] = values[entity - window.entity_start]
        if any(set(rows[step]) != set(query.entity_indices) for step in selected):
            raise BackendError("HISTORY_OUTPUT_INVALID", "Incomplete history response tiles")
        self.status(identity, project, status.job.job_id)
        return HistoryChunk(field=query.field, entity_indices=query.entity_indices,
            samples=tuple(HistorySample(time_index=step, time_s=times[step],
                values=tuple(rows[step][e] for e in query.entity_indices)) for step in selected))

    def metadata(self, identity: AuthenticatedIdentity, project: UUID, job: UUID) -> HistoryMetadata:
        saved = self.receipt(identity, project, job)
        result = saved["result"]
        status = self.status(identity, project, job)
        parent = self.modal.get(identity, project, status.source.source_result_id)
        assert status.output is not None
        reply = HistoryMetadata(job_id=job, artifact_checksum=status.output.artifact.checksum,
            settings=status.source.query.settings, channels=tuple(result["channels"]),
            dof_keys=tuple((d.node_id, d.dof) for d in parent.header.dofs),
            sample_count=len(result["steps"]), minima=tuple(result["minima"]),
            maxima=tuple(result["maxima"]), minimum_internal_steps=tuple(result["minimum_internal_steps"]),
            maximum_internal_steps=tuple(result["maximum_internal_steps"]))
        if len(reply.model_dump_json().encode()) > 2097152:
            raise BackendError("QUERY_TOO_LARGE", "History metadata exceeds bounded profile")
        return reply
