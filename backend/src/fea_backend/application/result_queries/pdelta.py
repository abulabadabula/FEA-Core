"""P-Delta review/admission/query; frozen static plan is an input scope, never a linear result."""

import json
import re
from datetime import UTC, datetime
from uuid import UUID

from fea_backend.application.analysis_plans.planner import plan_hash
from fea_backend.application.jobs.service import JobService
from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.domain.jobs import JobOptions
from fea_backend.domain.models import CanonicalModel, Issue
from fea_backend.domain.nonlinear_cases import nonlinear_static_cases
from fea_backend.domain.advanced3d import ResponseChannel, IterationRecord
from pydantic import TypeAdapter
from fea_backend.domain.pdelta_task import (
    FrozenPDeltaTask, PDeltaRequest, PDeltaReview, PDeltaSubmission, PDeltaStatus, PDeltaReceipt,
    PDeltaQuery, PDeltaResponsePage, PDeltaResponseRow, PDeltaIterationPage, PDeltaDeformation, PDeltaDeformationQuery, PDeltaMemberQuery, PDeltaMemberPage,
)
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.serialization import contract_hash, digest
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import source_hash


class PDeltaService:
    def __init__(self, jobs: JobService, artifacts: ArtifactService):
        self.jobs, self.artifacts = jobs, artifacts

    def review(self, identity: AuthenticatedIdentity, project: UUID, plan_id: UUID,
               request: PDeltaRequest) -> PDeltaReview:
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        self.jobs.authorization.revalidate(identity, project, "model:read")
        with self.jobs.work(scope) as uow:
            frozen = uow.plans.record(plan_id)
            snapshot = uow.revisions.get(scope, frozen.plan.revision_id)
        plan, execution = frozen.plan, frozen.plan.execution
        if execution is None or execution.test_only or plan_hash(plan) != plan.plan_hash:
            raise BackendError("PLAN_INTEGRITY_INVALID", "Frozen production input plan required")
        if frozen.expires_at <= datetime.now(UTC):
            raise BackendError("PLAN_EXPIRED", "Create a fresh model/load plan before P-Delta review")
        source = CanonicalModel.model_validate(json.loads(snapshot.canonical_json)["model"])
        issues = []
        def issue(code: str, message: str, pointer: str = "", ids: tuple[str, ...] = ()) -> None:
            issues.append(Issue(code=code, message=message, pointer=pointer, entity_ids=ids,
                                stage="capability", severity="error"))
        if source.dimension != 3 or plan.request.kind != "linear_static" or not plan.solver.engine.startswith("native-"):
            issue("PDELTA_INPUT_PLAN_UNSUPPORTED", "A frozen native 3D static model/load plan is required")
        if execution.settings.compiler.constraint_policy != "spatial_rigid_3d":
            issue("PDELTA_CONSTRAINT_POLICY", "Explicit spatial_rigid_3d reduction is required")
        if any(d.value != 0 for d in execution.settings.compiler.prescribed_displacements):
            issue("PDELTA_PRESCRIBED_UNSUPPORTED", "Nonzero prescribed movements are unsupported")
        if not source.elements:
            issue("PDELTA_MODEL_EMPTY", "An EB frame model is required")
        for index, element in enumerate(source.elements):
            if element.kind != "frame3d" or element.formulation != "euler_bernoulli":
                issue("PDELTA_ELEMENT_UNSUPPORTED", "EB initial-force analysis requires every element to be an EB frame",
                      f"/elements/{index}", (element.id,))
        dag = {c.id: c for c in execution.case_dag}
        for case in request.settings.case_ids:
            if case not in plan.request.case_ids or case not in dag or dag[case].kind not in {"linear_static", "linear_add"}:
                issue("PDELTA_CASE_UNSUPPORTED", "Select only explicitly reviewed static cases/combinations; envelopes are unsupported",
                      "/settings/case_ids", (case,))
        defined_cases = nonlinear_static_cases(snapshot.canonical_json)
        for case in request.settings.case_ids:
            if case not in defined_cases:
                continue
            saved = defined_cases[case]
            if not isinstance(saved, dict) or saved.get("geometric_nonlinearity") != "p_delta":
                issue("PDELTA_CASE_UNSUPPORTED", "The saved case does not select P-Delta geometry",
                      "/settings/case_ids", (case,))
            elif saved.get("p_delta") != request.settings.model_dump(mode="json"):
                issue("PDELTA_CASE_SETTINGS_CHANGED", "Use the P-Delta controls from the saved load case",
                      "/settings", (case,))
        policy = self.jobs.plans.limits(scope.tenant_id)
        if (request.wall_time_seconds > min(execution.budgets.wall_time_seconds, policy.wall_time_seconds)
                or request.memory_mib > min(execution.budgets.memory_mib, policy.memory_mib)):
            issue("PLAN_LIMITS_CHANGED", "P-Delta resources exceed reviewed/current policy limits")
        if len(source.nodes) * 6 > 6000 or len(source.elements) > 2000:
            issue("PDELTA_RESOURCE_LIMIT", "Bounded production profile is limited to6000 physical DOFs/2000 members")
        if request.settings.load_steps * request.settings.max_iterations * len(request.settings.case_ids) > 100000:
            issue("PDELTA_RESOURCE_LIMIT", "Iteration-history budget exceeded")
        if issues:
            return PDeltaReview(task=None, review_hash=None, issues=tuple(issues))
        task = FrozenPDeltaTask(source_plan_id=plan.plan_id, source_plan_hash=plan.plan_hash,
            revision_id=plan.revision_id, compiled_hash=execution.compiled_hash,
            runtime_source_hash=source_hash(), **request.model_dump())
        return PDeltaReview(task=task, review_hash=contract_hash(task))

    def submit(self, identity: AuthenticatedIdentity, project: UUID, plan_id: UUID,
               body: PDeltaSubmission, key: str) -> PDeltaStatus:
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        self.jobs.authorization.revalidate(identity, project, "model:read")
        if body.task.source_plan_id != plan_id:
            raise BackendError("PDELTA_REVIEW_CONFLICT", "Task plan differs from submission URL")
        if re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", key) is None:
            raise BackendError("IDEMPOTENCY_KEY_INVALID", "Opaque idempotency key required")
        key_hash, request_hash = digest(("pdelta:" + key).encode()), contract_hash(body)
        with self.jobs.work(scope) as uow:
            previous = uow.jobs.idempotent(key_hash, request_hash)
        if previous is not None:
            return self.status(identity, project, previous.job_id)
        request = PDeltaRequest(settings=body.task.settings, wall_time_seconds=body.task.wall_time_seconds,
                               memory_mib=body.task.memory_mib)
        review = self.review(identity, project, plan_id, request)
        if review.task != body.task or review.review_hash != body.expected_review_hash or review.issues:
            raise BackendError("PDELTA_REVIEW_CONFLICT", "Review the complete P-Delta scope/settings again")
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        self.jobs.authorization.revalidate(identity, project, "model:read")
        with self.jobs.work(scope) as uow:
            plan = uow.plans.get(scope, plan_id)
            job = uow.jobs.submit(plan, identity, key_hash, request_hash, JobOptions(max_attempts=1),
                self.jobs.policy, pdelta=body.task, require_unexpired_plan=True)
            uow.commit()
        return self.status(identity, project, job.job_id)

    def status(self, identity: AuthenticatedIdentity, project: UUID, job: UUID) -> PDeltaStatus:
        scope = self.jobs.authorization.revalidate(identity, project, "results:read")[1]
        with self.jobs.work(scope) as uow:
            return uow.jobs.pdelta_status(job)

    def receipt(self, identity: AuthenticatedIdentity, project: UUID, job: UUID) -> PDeltaReceipt:
        status = self.status(identity, project, job)
        if status.job.state != "succeeded" or status.output is None:
            raise BackendError("PDELTA_RESULT_NOT_READY", "P-Delta has no published result")
        reference = status.output.artifact
        payload = bytearray()
        with self.artifacts.open_range(identity, project, reference.artifact_id) as (descriptor, chunks):
            if descriptor.reference() != reference:
                raise BackendError("PDELTA_OUTPUT_INVALID", "P-Delta artifact descriptor differs")
            for chunk in chunks:
                if len(payload) + len(chunk) > reference.byte_length:
                    raise BackendError("PDELTA_OUTPUT_INVALID", "P-Delta artifact length differs")
                payload.extend(chunk)
        if len(payload) != reference.byte_length or digest(bytes(payload)) != reference.checksum:
            raise BackendError("PDELTA_OUTPUT_INVALID", "P-Delta artifact checksum differs")
        try:
            value = PDeltaReceipt.model_validate_json(payload)
        except ValueError as exc:
            raise BackendError("PDELTA_OUTPUT_INVALID", "Invalid P-Delta receipt") from exc
        if (contract_hash(value) != status.output.receipt_hash
                or contract_hash(status.source) != status.output.task_hash
                or value.settings != status.source.settings or value.compiled_hash != status.source.compiled_hash
                or value.runtime_source_hash != status.source.runtime_source_hash):
            raise BackendError("PDELTA_OUTPUT_INVALID", "P-Delta receipt binding differs")
        self.artifacts.reauthorize(identity, project, reference.artifact_id)
        self.status(identity, project, job)
        return value

    def _indexed(self, identity, project, job, query):
        status = self.status(identity, project, job)
        if status.job.state != "succeeded" or status.output is None:
            raise BackendError("PDELTA_RESULT_NOT_READY", "P-Delta has no published result")
        if contract_hash(status.source) != status.output.task_hash:
            raise BackendError("PDELTA_OUTPUT_INVALID", "P-Delta task binding differs")
        index = status.output.index
        if index is None:
            return status, None
        if tuple(c.case_id for c in index.cases) != status.source.settings.case_ids:
            raise BackendError("PDELTA_OUTPUT_INVALID", "P-Delta indexed cases differ")
        case = next((c for c in index.cases if c.case_id == query.case_id), None)
        if case is None:
            raise BackendError("QUERY_INVALID", "Unknown indexed P-Delta case")
        return status, case

    def _rows(self, identity, project, status, case, query, field, adapter):
        count = case.iterations if field == "history" else case.dofs if field == "displacements" else case.responses
        if query.offset > count:
            raise BackendError("QUERY_INVALID", "Invalid indexed P-Delta offset")
        end = min(count, query.offset + query.limit)
        rows = []
        for block in status.output.index.blocks:
            if (block.case_id != case.case_id or block.field != field
                    or block.first_row >= end or block.first_row + block.row_count <= query.offset):
                continue
            fragment = self.artifacts.read_history_range(identity, project, status.output.artifact,
                offset=block.offset, length=block.length, checksum=block.checksum)
            try:
                values = adapter.validate_json(b'[' + fragment + b']')
            except ValueError as exc:
                raise BackendError("PDELTA_OUTPUT_INVALID", "Invalid indexed P-Delta row block") from exc
            if len(values) != block.row_count:
                raise BackendError("PDELTA_OUTPUT_INVALID", "P-Delta block row count differs")
            rows.extend(values[max(0, query.offset - block.first_row):min(block.row_count, end - block.first_row)])
        if len(rows) != end - query.offset:
            raise BackendError("PDELTA_OUTPUT_INVALID", "P-Delta indexed coverage differs")
        return tuple(rows), end if end < count else None

    def responses(self, identity: AuthenticatedIdentity, project: UUID, job: UUID,
                  query: PDeltaQuery) -> PDeltaResponsePage:
        status, case = self._indexed(identity, project, job, query)
        if case is not None:
            channels, next_offset = self._rows(identity, project, status, case, query, "channels", TypeAdapter(list[ResponseChannel]))
            values, _ = self._rows(identity, project, status, case, query, "values", TypeAdapter(list[float]))
            page = PDeltaResponsePage(job_id=job, artifact_checksum=status.output.artifact.checksum,
                case_id=query.case_id, settings=status.source.settings,
                rows=tuple(PDeltaResponseRow(index=query.offset + i, channel=c, value=v)
                           for i, (c, v) in enumerate(zip(channels, values))), next_offset=next_offset)
            if len(page.model_dump_json().encode()) > 1048576:
                raise BackendError("QUERY_TOO_LARGE", "P-Delta response exceeds page budget")
            self.artifacts.reauthorize(identity, project, status.output.artifact.artifact_id)
            self.status(identity, project, job)
            return page
        receipt = self.receipt(identity, project, job)
        result = next((r for r in receipt.results if r.case_id == query.case_id), None)
        if result is None or query.offset > len(result.values):
            raise BackendError("QUERY_INVALID", "Invalid P-Delta case/offset")
        end = min(len(result.values), query.offset + query.limit)
        status = self.status(identity, project, job)
        assert status.output is not None
        page = PDeltaResponsePage(job_id=job, artifact_checksum=status.output.artifact.checksum,
            case_id=result.case_id, settings=receipt.settings,
            rows=tuple(PDeltaResponseRow(index=i, channel=result.channels[i], value=result.values[i])
                       for i in range(query.offset, end)), next_offset=end if end < len(result.values) else None)
        if len(page.model_dump_json().encode()) > 1048576:
            raise BackendError("QUERY_TOO_LARGE", "P-Delta response exceeds page budget")
        return page

    def iterations(self, identity: AuthenticatedIdentity, project: UUID, job: UUID,
                   query: PDeltaQuery) -> PDeltaIterationPage:
        status, case = self._indexed(identity, project, job, query)
        if case is not None:
            rows, next_offset = self._rows(identity, project, status, case, query, "history", TypeAdapter(list[IterationRecord]))
            page = PDeltaIterationPage(job_id=job, artifact_checksum=status.output.artifact.checksum,
                case_id=query.case_id, rows=rows, next_offset=next_offset)
            self.artifacts.reauthorize(identity, project, status.output.artifact.artifact_id)
            self.status(identity, project, job)
            return page
        receipt = self.receipt(identity, project, job)
        result = next((r for r in receipt.results if r.case_id == query.case_id), None)
        if result is None or query.offset > len(result.history):
            raise BackendError("QUERY_INVALID", "Invalid P-Delta case/iteration offset")
        end = min(len(result.history), query.offset + query.limit)
        status = self.status(identity, project, job)
        assert status.output is not None
        return PDeltaIterationPage(job_id=job, artifact_checksum=status.output.artifact.checksum,
            case_id=result.case_id, rows=result.history[query.offset:end],
            next_offset=end if end < len(result.history) else None)


    def deformation(self, identity, project, job, query: PDeltaDeformationQuery) -> PDeltaDeformation:
        status, case = self._indexed(identity, project, job, query)
        if case is None or case.dofs is None or status.output.geometry is None:
            raise BackendError("PDELTA_GEOMETRY_UNAVAILABLE", "This result has no frozen compiled display geometry")
        geometry = status.output.geometry
        values = []
        for offset in range(0, case.dofs, 200):
            rows, _ = self._rows(identity, project, status, case,
                PDeltaQuery(case_id=query.case_id, offset=offset, limit=200), "displacements", TypeAdapter(list[float]))
            values.extend(rows)
        if any(i < 0 or i >= len(values) for node in geometry.nodes for i in node.translation_indices):
            raise BackendError("PDELTA_OUTPUT_INVALID", "Frozen display DOF indices differ")
        result = PDeltaDeformation(job_id=job, revision_id=status.source.revision_id,
            compiled_hash=status.source.compiled_hash, artifact_checksum=status.output.artifact.checksum,
            case_id=query.case_id, geometry=geometry,
            translations=tuple(tuple(values[i] for i in n.translation_indices) for n in geometry.nodes))
        if len(result.model_dump_json().encode()) > 2097152:
            raise BackendError("QUERY_TOO_LARGE", "P-Delta deformation exceeds display budget")
        self.artifacts.reauthorize(identity, project, status.output.artifact.artifact_id)
        self.status(identity, project, job)
        return result


    def member(self, identity, project, job, query: PDeltaMemberQuery) -> PDeltaMemberPage:
        status, case = self._indexed(identity, project, job, query)
        if case is None or not status.output.members:
            raise BackendError("PDELTA_MEMBER_VIEW_UNAVAILABLE", "This result has no frozen member mapping")
        member = next((m for m in status.output.members if m.analysis_id == query.analysis_id), None)
        if member is None:
            raise BackendError("QUERY_INVALID", "Unknown frozen P-Delta member")
        selection = PDeltaQuery(case_id=query.case_id, offset=member.response_start, limit=12)
        channels, _ = self._rows(identity, project, status, case, selection, "channels", TypeAdapter(list[ResponseChannel]))
        values, _ = self._rows(identity, project, status, case, selection, "values", TypeAdapter(list[float]))
        page = PDeltaMemberPage(job_id=job, revision_id=status.source.revision_id,
            compiled_hash=status.source.compiled_hash, artifact_checksum=status.output.artifact.checksum,
            case_id=query.case_id, member=member, rows=tuple(PDeltaResponseRow(index=member.response_start+i,
                channel=c, value=v) for i, (c,v) in enumerate(zip(channels,values))))
        if len(page.model_dump_json().encode()) > 65536:
            raise BackendError("QUERY_TOO_LARGE", "P-Delta member view exceeds page budget")
        self.artifacts.reauthorize(identity, project, status.output.artifact.artifact_id)
        self.status(identity, project, job)
        return page
