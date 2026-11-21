"""Authorized axial-only model review and durable state queries; no FE assembly/solve in HTTP."""

import json
import math
import re
from datetime import UTC, datetime
from uuid import UUID

from fea_backend.application.analysis_plans.planner import plan_hash
from fea_backend.application.jobs.service import JobService
from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.domain.jobs import JobOptions
from fea_backend.domain.models import CanonicalModel, Issue
from fea_backend.domain.unilateral_task import (
    FrozenAxialTask, AxialRequest, AxialReview, AxialSubmission, AxialStatus,
    AxialQuery, AxialStatePage, AxialDofPage, AxialDofRow, AxialTransitionPage, AxialTransitionRow,
)
from fea_backend.domain.unilateral_results import CanonicalAxialReceipt
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.serialization import contract_hash, digest
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import source_hash


def active_patterns(dag, selected: tuple[str, ...]) -> set[str]:
    definitions = {c.id: c for c in dag}
    closure, pending = set(selected), list(selected)
    while pending:
        key = pending.pop()
        case = definitions.get(key)
        if case is None or case.kind not in {"linear_static", "linear_add"}:
            raise BackendError("UNILATERAL_CASE_UNSUPPORTED", "Selected load DAG is not static")
        for dependency in case.cases:
            if dependency.case_id not in closure:
                closure.add(dependency.case_id); pending.append(dependency.case_id)
    expanded = {}
    work = 0
    for case in dag:
        if case.id not in closure:
            continue
        vector = {}
        pairs = ((p.pattern_id, p.factor) for p in case.patterns) if case.kind == "linear_static" else (
            (pattern, item.factor * factor) for item in case.cases
            for pattern, factor in expanded[item.case_id].items())
        for pattern, factor in pairs:
            work += 1
            if work > 500000:
                raise BackendError("UNILATERAL_RESOURCE_LIMIT", "Load-DAG expansion budget exceeded")
            vector[pattern] = vector.get(pattern, 0.0) + factor
            if not math.isfinite(vector[pattern]):
                raise BackendError("UNILATERAL_CASE_UNSUPPORTED", "Resolved pattern factors are nonfinite")
        expanded[case.id] = vector
    return {p for case in selected for p, factor in expanded[case].items() if factor != 0}


class AxialService:
    def __init__(self, jobs: JobService, artifacts: ArtifactService):
        self.jobs, self.artifacts = jobs, artifacts

    def review(self, identity: AuthenticatedIdentity, project: UUID, plan_id: UUID,
               request: AxialRequest) -> AxialReview:
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        self.jobs.authorization.revalidate(identity, project, "model:read")
        with self.jobs.work(scope) as uow:
            frozen = uow.plans.record(plan_id)
            snapshot = uow.revisions.get(scope, frozen.plan.revision_id)
        plan, execution = frozen.plan, frozen.plan.execution
        if execution is None or execution.test_only or plan_hash(plan) != plan.plan_hash:
            raise BackendError("PLAN_INTEGRITY_INVALID", "Frozen production input plan required")
        if snapshot.content_hash != plan.revision_hash:
            raise BackendError("PLAN_INTEGRITY_INVALID", "Frozen input revision differs")
        if frozen.expires_at <= datetime.now(UTC):
            raise BackendError("PLAN_EXPIRED", "Create a fresh input scope before axial review")
        source = CanonicalModel.model_validate(json.loads(snapshot.canonical_json)["model"])
        issues = []
        def issue(code, message, pointer="", ids=()):
            issues.append(Issue(code=code, message=message, pointer=pointer, entity_ids=ids,
                                stage="capability", severity="error"))
        if source.dimension != 3 or plan.request.kind != "linear_static" or not plan.solver.engine.startswith("native-"):
            issue("UNILATERAL_INPUT_PLAN_UNSUPPORTED", "A frozen native3D static model/load scope is required")
        if source.constraints or execution.settings.compiler.constraint_policy not in {"reject", "spatial_rigid_3d"}:
            issue("UNILATERAL_CONSTRAINT_UNSUPPORTED", "Only global fixed supports without MPC are supported")
        if execution.mesh is not None:
            issue("UNILATERAL_MESH_UNSUPPORTED", "The original source topology must be preserved")
        if not 2 <= len(source.nodes) <= 200 or not 1 <= len(source.elements) <= 1000:
            issue("UNILATERAL_RESOURCE_LIMIT", "Require2–200 original nodes and1–1000 members")
        fixed = {(s.node_id, d): 0.0 for s in source.supports for d in s.fixed_dofs}
        for prescribed in execution.settings.compiler.prescribed_displacements:
            fixed[prescribed.node_id, prescribed.dof] = prescribed.value
            if prescribed.value != 0:
                issue("UNILATERAL_MOVEMENT_UNSUPPORTED", "Nonzero prescribed movements are unsupported",
                      "/settings/compiler/prescribed_displacements", (prescribed.node_id,))
        for index, node in enumerate(source.nodes):
            if any(fixed.get((node.id, d)) != 0 for d in ("RX", "RY", "RZ")):
                issue("UNILATERAL_FREE_ROTATION", "Explicit zero RX/RY/RZ restraints are required",
                      f"/nodes/{index}", (node.id,))
        free = sum((n.id, d) not in fixed for n in source.nodes for d in ("UX", "UY", "UZ"))
        if not 1 <= free <= 300:
            issue("UNILATERAL_DOF_LIMIT", "Require1–300 explicit free translations")
        for index, element in enumerate(source.elements):
            if (element.kind != "frame3d" or element.formulation != "euler_bernoulli"
                    or element.releases_i or element.releases_j or element.end_geometry is not None
                    or element.stiffness_modifiers is not None):
                issue("UNILATERAL_MEMBER_UNSUPPORTED", "Unreleased source EB geometry without end regions/modifiers is required",
                      f"/elements/{index}", (element.id,))
        if {a.element_id for a in request.settings.assignments} != {e.id for e in source.elements}:
            issue("UNILATERAL_ASSIGNMENT_COVERAGE", "Every original member needs an explicit axial behavior", "/settings/assignments")
        if not set(request.settings.case_ids) <= set(plan.request.case_ids):
            issue("UNILATERAL_CASE_UNSUPPORTED", "All selected cases/combinations must be explicitly included in the input scope", "/settings/case_ids")
        else:
            try:
                used = active_patterns(execution.case_dag, request.settings.case_ids)
                if any(p.id in used and p.self_weight_multiplier != 0 for p in source.load_patterns):
                    issue("UNILATERAL_SELF_WEIGHT_UNSUPPORTED", "Active self-weight is unsupported")
                for index, load in enumerate(source.loads):
                    if load.pattern_id in used and (load.kind != "nodal" or any(v != 0 for v in load.moment)):
                        issue("UNILATERAL_LOAD_UNSUPPORTED", "Only explicit nodal forces are supported", f"/loads/{index}", (load.target_id,))
            except BackendError as exc:
                issue(exc.code, exc.message, "/settings/case_ids")
        policy = self.jobs.plans.limits(scope.tenant_id)
        if (request.wall_time_seconds > min(execution.budgets.wall_time_seconds, policy.wall_time_seconds)
                or request.memory_mib > min(execution.budgets.memory_mib, policy.memory_mib)):
            issue("PLAN_LIMITS_CHANGED", "Axial resources exceed reviewed/current policy")
        if issues:
            return AxialReview(task=None, review_hash=None, issues=tuple(issues))
        task = FrozenAxialTask(source_plan_id=plan_id, source_plan_hash=plan.plan_hash,
            revision_id=plan.revision_id, compiled_hash=execution.compiled_hash,
            runtime_source_hash=source_hash(), **request.model_dump())
        return AxialReview(task=task, review_hash=contract_hash(task))

    def submit(self, identity: AuthenticatedIdentity, project: UUID, plan_id: UUID,
               body: AxialSubmission, key: str) -> AxialStatus:
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        self.jobs.authorization.revalidate(identity, project, "model:read")
        if body.task.source_plan_id != plan_id:
            raise BackendError("UNILATERAL_REVIEW_CONFLICT", "Task plan differs from submission URL")
        if re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", key) is None:
            raise BackendError("IDEMPOTENCY_KEY_INVALID", "Opaque idempotency key required")
        key_hash, request_hash = digest(("axial:" + key).encode()), contract_hash(body)
        with self.jobs.work(scope) as uow:
            previous = uow.jobs.idempotent(key_hash, request_hash)
        if previous is not None:
            return self.status(identity, project, previous.job_id)
        request = AxialRequest(settings=body.task.settings, wall_time_seconds=body.task.wall_time_seconds,
                               memory_mib=body.task.memory_mib)
        review = self.review(identity, project, plan_id, request)
        if review.task != body.task or review.review_hash != body.expected_review_hash or review.issues:
            raise BackendError("UNILATERAL_REVIEW_CONFLICT", "Review the complete Axial-only scope/settings again")
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        self.jobs.authorization.revalidate(identity, project, "model:read")
        with self.jobs.work(scope) as uow:
            plan = uow.plans.get(scope, plan_id)
            job = uow.jobs.submit(plan, identity, key_hash, request_hash, JobOptions(max_attempts=1),
                self.jobs.policy, axial=body.task, require_unexpired_plan=True)
            uow.commit()
        return self.status(identity, project, job.job_id)

    def status(self, identity: AuthenticatedIdentity, project: UUID, job: UUID) -> AxialStatus:
        scope = self.jobs.authorization.revalidate(identity, project, "results:read")[1]
        with self.jobs.work(scope) as uow:
            status = uow.jobs.axial_status(job)
            if status.diagnostic is not None and (status.job.state != "failed" or status.output is not None
                    or not status.diagnostic.report.matches(status.source, status.job.error_code)):
                raise BackendError("UNILATERAL_DIAGNOSTIC_INVALID", "Failure trace differs from frozen task")
            return status

    def receipt(self, identity: AuthenticatedIdentity, project: UUID, job: UUID) -> CanonicalAxialReceipt:
        status = self.status(identity, project, job)
        if status.job.state != "succeeded" or status.output is None:
            raise BackendError("UNILATERAL_RESULT_NOT_READY", "Axial-only has no published result")
        reference = status.output.artifact
        payload = bytearray()
        with self.artifacts.open_range(identity, project, reference.artifact_id) as (descriptor, chunks):
            if descriptor.reference() != reference:
                raise BackendError("UNILATERAL_OUTPUT_INVALID", "Axial-only artifact descriptor differs")
            for chunk in chunks:
                if len(payload) + len(chunk) > reference.byte_length:
                    raise BackendError("UNILATERAL_OUTPUT_INVALID", "Axial-only artifact length differs")
                payload.extend(chunk)
        if len(payload) != reference.byte_length or digest(bytes(payload)) != reference.checksum:
            raise BackendError("UNILATERAL_OUTPUT_INVALID", "Axial-only artifact checksum differs")
        try:
            value = CanonicalAxialReceipt.model_validate_json(payload)
        except ValueError as exc:
            raise BackendError("UNILATERAL_OUTPUT_INVALID", "Invalid Axial-only receipt") from exc
        if (contract_hash(value) != status.output.receipt_hash
                or contract_hash(status.source) != status.output.task_hash
                or value.settings != status.source.settings or value.compiled_hash != status.source.compiled_hash
                or value.runtime_source_hash != status.source.runtime_source_hash
                or value.revision_id != status.source.revision_id
                or value.dependency_hash != status.output.dependency_hash
                or value.axial_input_hash != status.output.axial_input_hash):
            raise BackendError("UNILATERAL_OUTPUT_INVALID", "Axial-only receipt binding differs")
        self.artifacts.reauthorize(identity, project, reference.artifact_id)
        self.status(identity, project, job)
        return value

    def _case(self, identity, project, job, query):
        receipt = self.receipt(identity, project, job)
        result = next((r for r in receipt.results if r.case_id == query.case_id), None)
        if result is None:
            raise BackendError("QUERY_INVALID", "Invalid axial case")
        status = self.status(identity, project, job)
        assert status.output is not None
        return receipt, result, status.output.artifact.checksum

    def _bounded(self, page):
        if len(page.model_dump_json().encode()) > 1048576:
            raise BackendError("QUERY_TOO_LARGE", "Axial page exceeds1MiB; reduce limit")
        return page

    def states(self, identity: AuthenticatedIdentity, project: UUID, job: UUID, query: AxialQuery) -> AxialStatePage:
        _, result, checksum = self._case(identity, project, job, query)
        if query.offset > len(result.members):
            raise BackendError("QUERY_INVALID", "Invalid axial member offset")
        end = min(query.offset + query.limit, len(result.members))
        return self._bounded(AxialStatePage(job_id=job, artifact_checksum=checksum, case_id=query.case_id,
            rows=result.members[query.offset:end], next_offset=end if end < len(result.members) else None))

    def dofs(self, identity: AuthenticatedIdentity, project: UUID, job: UUID, query: AxialQuery) -> AxialDofPage:
        receipt, result, checksum = self._case(identity, project, job, query)
        if query.offset > len(receipt.dof_keys):
            raise BackendError("QUERY_INVALID", "Invalid source DOF offset")
        end = min(query.offset + query.limit, len(receipt.dof_keys))
        return self._bounded(AxialDofPage(job_id=job, artifact_checksum=checksum, case_id=query.case_id,
            rows=tuple(AxialDofRow(index=i, node_id=receipt.dof_keys[i][0], dof=receipt.dof_keys[i][1],
                displacement=result.displacements[i], support_action=result.support_actions[i])
                for i in range(query.offset, end)), next_offset=end if end < len(receipt.dof_keys) else None))

    def transitions(self, identity: AuthenticatedIdentity, project: UUID, job: UUID, query: AxialQuery) -> AxialTransitionPage:
        receipt, result, checksum = self._case(identity, project, job, query)
        if query.offset > len(result.history):
            raise BackendError("QUERY_INVALID", "Invalid active-set iteration offset")
        end = min(query.offset + query.limit, len(result.history))
        return self._bounded(AxialTransitionPage(job_id=job, artifact_checksum=checksum, case_id=query.case_id,
            rows=tuple(AxialTransitionRow(iteration=h.iteration, residual_n=h.residual_n,
                trial_active=tuple(m for m, active in zip(receipt.member_ids, h.trial_active, strict=True) if active),
                active=tuple(m for m, active in zip(receipt.member_ids, h.active, strict=True) if active))
                for h in result.history[query.offset:end]), next_offset=end if end < len(result.history) else None))
