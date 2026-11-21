"""Authorized hinge path review and bounded material-static queries; no FE assembly/solve in HTTP."""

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
from fea_backend.domain.material_static_task import (
    FrozenMaterialStaticTask, MaterialStaticRequest, MaterialStaticReview, MaterialStaticSubmission,
    MaterialStaticStatus, MaterialStaticArtifact, MaterialPathQuery, MaterialPathPage, MaterialPathRow,
    MaterialStateQuery, MaterialHingePage, MaterialDofPage, MaterialDofRow, MaterialIterationPage,
    MaterialLayerQuery, MaterialLayerPage,
)
from fea_backend.domain.material_static import MaterialStaticReceipt
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.serialization import contract_hash, digest
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import source_hash


class MaterialStaticService:
    def __init__(self, jobs: JobService, artifacts: ArtifactService):
        self.jobs, self.artifacts = jobs, artifacts

    def review(self, identity: AuthenticatedIdentity, project: UUID, plan_id: UUID,
               request: MaterialStaticRequest) -> MaterialStaticReview:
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
            raise BackendError("PLAN_EXPIRED", "Create a fresh input scope before material-static review")
        source = CanonicalModel.model_validate(json.loads(snapshot.canonical_json)["model"])
        issues = []
        def issue(code, message, pointer="", ids=()):
            issues.append(Issue(code=code, message=message, pointer=pointer, entity_ids=ids,
                                stage="capability", severity="error"))
        settings = request.definition.settings
        if source.dimension != 3 or plan.request.kind != "linear_static" or not plan.solver.engine.startswith("native-"):
            issue("MATERIAL_STATIC_INPUT_PLAN_UNSUPPORTED", "A frozen native3D static model/load scope is required")
        if execution.settings.compiler.constraint_policy != "spatial_rigid_3d":
            issue("MATERIAL_STATIC_CONSTRAINT_UNSUPPORTED", "Spatial rigid constraint reduction is required")
        if execution.mesh is not None:
            issue("MATERIAL_STATIC_MESH_UNSUPPORTED", "This material subset requires original source topology")
        if not 2 <= len(source.nodes) <= 1000 or not 1 <= len(source.elements) <= 1000:
            issue("MATERIAL_STATIC_RESOURCE_LIMIT", "Require2ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Å“1000 original nodes and1ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Å“1000 members")
        for prescribed in execution.settings.compiler.prescribed_displacements:
            if prescribed.value != 0:
                issue("MATERIAL_STATIC_MOVEMENT_UNSUPPORTED", "Nonzero prescribed movements are unsupported",
                      "/settings/compiler/prescribed_displacements", (prescribed.node_id,))
        elements = {e.id: e for e in source.elements}
        layered = request.definition.material_policy == "fixed_geometry_j2_mitc4_layers"
        for index, element in enumerate(source.elements):
            frame = element.kind == "frame3d" and element.formulation == "euler_bernoulli"
            shell = (layered and element.kind == "surface" and element.formulation == "Shell-Thick"
                     and len(element.node_ids) == 4 and element.stiffness_modifiers is None and not element.openings)
            if not (frame or shell):
                issue("MATERIAL_STATIC_MEMBER_UNSUPPORTED", "Require EB frames or original unmodified Q4 MITC4 thick shells for the layered policy",
                      f"/elements/{index}", (element.id,))
        sections = {section.id: section for section in source.sections}
        for index, assignment in enumerate(settings.constitutive.shells):
            element = elements.get(assignment.element_id)
            pointer = f"/definition/settings/constitutive/shells/{index}"
            if (element is None or element.kind != "surface" or element.formulation != "Shell-Thick"
                    or len(element.node_ids) != 4 or element.stiffness_modifiers is not None or element.openings):
                issue("LAYERED_SHELL_UNSUPPORTED", "Layer assignment requires an original unmodified Q4 Shell-Thick without openings", pointer, (assignment.element_id,))
                continue
            section = sections.get(element.section_id)
            if (section is None or section.kind != "surface" or section.behavior != "Shell-Thick"
                    or not math.isclose(sum(l.thickness for l in assignment.layers), section.thickness, rel_tol=1e-10, abs_tol=0)):
                issue("LAYER_THICKNESS_MISMATCH", "Sum of layer thicknesses must equal the physical shell section thickness in metres", pointer, (assignment.element_id,))
        for index, hinge in enumerate(settings.constitutive.hinges):
            element = elements.get(hinge.element_id)
            if (element is None or element.kind != "frame3d" or element.releases_i or element.releases_j
                    or element.end_geometry is not None or element.stiffness_modifiers is not None):
                issue("MATERIAL_STATIC_HINGE_MEMBER_UNSUPPORTED", "Hinges require an existing unreleased, unmodified source frame without end regions",
                      f"/definition/settings/constitutive/hinges/{index}", (hinge.element_id,))
        selected = {settings.case_id} | ({settings.preload_case_id} if settings.preload_case_id else set())
        if not selected <= set(plan.request.case_ids):
            issue("MATERIAL_STATIC_CASE_UNSUPPORTED", "Main and preload cases must both be included in the frozen scope", "/definition/settings")
        if settings.control == "displacement":
            if settings.control_node not in {n.id for n in source.nodes}:
                issue("MATERIAL_STATIC_CONTROL_MISSING", "Control source node does not exist", "/definition/settings/control_node")
            if any(s.node_id == settings.control_node and settings.control_dof in s.fixed_dofs for s in source.supports):
                issue("MATERIAL_STATIC_CONTROL_FIXED", "Control translation is explicitly restrained", "/definition/settings/control_dof")
        sample_count = len(settings.targets) + (settings.preload_steps if settings.preload_case_id else 0)
        if sample_count * settings.newton.max_iterations > 100000:
            issue("MATERIAL_STATIC_RESOURCE_LIMIT", "Path iteration history exceeds100000 records", "/definition/settings/targets")
        policy = self.jobs.plans.limits(scope.tenant_id)
        if (request.wall_time_seconds > min(execution.budgets.wall_time_seconds, policy.wall_time_seconds)
                or request.memory_mib > min(execution.budgets.memory_mib, policy.memory_mib)):
            issue("PLAN_LIMITS_CHANGED", "Material-static resources exceed reviewed/current policy")
        if issues:
            return MaterialStaticReview(task=None, review_hash=None, issues=tuple(issues))
        task = FrozenMaterialStaticTask(source_plan_id=plan_id, source_plan_hash=plan.plan_hash,
            revision_id=plan.revision_id, compiled_hash=execution.compiled_hash,
            runtime_source_hash=source_hash(), **request.model_dump())
        return MaterialStaticReview(task=task, review_hash=contract_hash(task))

    def submit(self, identity: AuthenticatedIdentity, project: UUID, plan_id: UUID,
               body: MaterialStaticSubmission, key: str) -> MaterialStaticStatus:
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        self.jobs.authorization.revalidate(identity, project, "model:read")
        if body.task.source_plan_id != plan_id:
            raise BackendError("MATERIAL_STATIC_REVIEW_CONFLICT", "Task plan differs from submission URL")
        if re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", key) is None:
            raise BackendError("IDEMPOTENCY_KEY_INVALID", "Opaque idempotency key required")
        key_hash, request_hash = digest(("material-static:" + key).encode()), contract_hash(body)
        with self.jobs.work(scope) as uow:
            previous = uow.jobs.idempotent(key_hash, request_hash)
        if previous is not None:
            return self.status(identity, project, previous.job_id)
        request = MaterialStaticRequest(definition=body.task.definition, wall_time_seconds=body.task.wall_time_seconds,
                               memory_mib=body.task.memory_mib)
        review = self.review(identity, project, plan_id, request)
        if review.task != body.task or review.review_hash != body.expected_review_hash or review.issues:
            raise BackendError("MATERIAL_STATIC_REVIEW_CONFLICT", "Review the complete Material-static scope/settings again")
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        self.jobs.authorization.revalidate(identity, project, "model:read")
        with self.jobs.work(scope) as uow:
            plan = uow.plans.get(scope, plan_id)
            job = uow.jobs.submit(plan, identity, key_hash, request_hash, JobOptions(max_attempts=1),
                self.jobs.policy, material_static=body.task, require_unexpired_plan=True)
            uow.commit()
        return self.status(identity, project, job.job_id)

    def status(self, identity: AuthenticatedIdentity, project: UUID, job: UUID) -> MaterialStaticStatus:
        scope = self.jobs.authorization.revalidate(identity, project, "results:read")[1]
        with self.jobs.work(scope) as uow:
            status = uow.jobs.material_static_status(job)
            if status.diagnostic is not None and (status.job.state != "failed" or status.output is not None
                    or not status.diagnostic.report.matches(status.source, status.job.error_code)):
                raise BackendError("MATERIAL_STATIC_DIAGNOSTIC_INVALID", "Failure trace differs from frozen task")
            return status

    def receipt(self, identity: AuthenticatedIdentity, project: UUID, job: UUID) -> MaterialStaticReceipt:
        status = self.status(identity, project, job)
        if status.job.state != "succeeded" or status.output is None:
            raise BackendError("MATERIAL_STATIC_RESULT_NOT_READY", "Material-static has no published result")
        reference = status.output.artifact
        payload = bytearray()
        with self.artifacts.open_range(identity, project, reference.artifact_id) as (descriptor, chunks):
            if descriptor.reference() != reference:
                raise BackendError("MATERIAL_STATIC_OUTPUT_INVALID", "Material-static artifact descriptor differs")
            for chunk in chunks:
                if len(payload) + len(chunk) > reference.byte_length:
                    raise BackendError("MATERIAL_STATIC_OUTPUT_INVALID", "Material-static artifact length differs")
                payload.extend(chunk)
        if len(payload) != reference.byte_length or digest(bytes(payload)) != reference.checksum:
            raise BackendError("MATERIAL_STATIC_OUTPUT_INVALID", "Material-static artifact checksum differs")
        try:
            bundle = MaterialStaticArtifact.model_validate_json(payload)
            value = bundle.receipt
        except ValueError as exc:
            raise BackendError("MATERIAL_STATIC_OUTPUT_INVALID", "Invalid Material-static receipt") from exc
        if (bundle.source != status.source or contract_hash(value) != status.output.receipt_hash
                or contract_hash(status.source) != status.output.task_hash
                or value.raw.dependency_hash != status.output.dependency_hash):
            raise BackendError("MATERIAL_STATIC_OUTPUT_INVALID", "Material-static receipt binding differs")
        self.artifacts.reauthorize(identity, project, reference.artifact_id)
        self.status(identity, project, job)
        return value

    def path(self, identity: AuthenticatedIdentity, project: UUID, job: UUID,
             query: MaterialPathQuery) -> MaterialPathPage:
        receipt = self.receipt(identity, project, job)
        status = self.status(identity, project, job)
        assert status.output is not None
        if query.offset > len(receipt.raw.samples):
            raise BackendError("QUERY_INVALID", "Invalid material path offset")
        monitor = None
        if query.monitor_node is not None:
            try:
                monitor = receipt.dof_keys.index((query.monitor_node, query.monitor_dof))
            except ValueError as exc:
                raise BackendError("QUERY_INVALID", "Monitor source DOF does not exist") from exc
        end = min(query.offset + query.limit, len(receipt.raw.samples))
        page = MaterialPathPage(job_id=job, artifact_checksum=status.output.artifact.checksum,
            definition=status.source.definition, monitor_node=query.monitor_node, monitor_dof=query.monitor_dof,
            rows=tuple(MaterialPathRow(step=s.step, phase=s.phase, target=s.target, load_factor=s.load_factor,
                control_displacement=s.control_displacement,
                monitor_displacement=s.displacements[monitor] if monitor is not None else None,
                base_wrench_global_origin=s.base_wrench_global_origin, residual=s.residual)
                for s in receipt.raw.samples[query.offset:end]),
            next_offset=end if end < len(receipt.raw.samples) else None)
        if len(page.model_dump_json().encode()) > 1048576:
            raise BackendError("QUERY_TOO_LARGE", "Material path page exceeds1MiB; reduce limit")
        return page

    def _sample(self, identity, project, job, query):
        receipt = self.receipt(identity, project, job)
        if query.step >= len(receipt.raw.samples):
            raise BackendError("QUERY_INVALID", "Invalid committed material path step")
        status = self.status(identity, project, job)
        assert status.output is not None
        return receipt, receipt.raw.samples[query.step], status.output.artifact.checksum

    def _bounded(self, page):
        if len(page.model_dump_json().encode()) > 1048576:
            raise BackendError("QUERY_TOO_LARGE", "Material state page exceeds1MiB; reduce limit")
        return page

    def hinges(self, identity: AuthenticatedIdentity, project: UUID, job: UUID,
               query: MaterialStateQuery) -> MaterialHingePage:
        _, sample, checksum = self._sample(identity, project, job, query)
        rows = tuple(v for v in sample.constitutive if v.kind == "hinge")
        if query.offset > len(rows):
            raise BackendError("QUERY_INVALID", "Invalid hinge state offset")
        end = min(query.offset + query.limit, len(rows))
        return self._bounded(MaterialHingePage(job_id=job, artifact_checksum=checksum, step=query.step,
            rows=rows[query.offset:end], next_offset=end if end < len(rows) else None))

    def dofs(self, identity: AuthenticatedIdentity, project: UUID, job: UUID,
             query: MaterialStateQuery) -> MaterialDofPage:
        receipt, sample, checksum = self._sample(identity, project, job, query)
        if query.offset > len(receipt.dof_keys):
            raise BackendError("QUERY_INVALID", "Invalid source DOF offset")
        end = min(query.offset + query.limit, len(receipt.dof_keys))
        return self._bounded(MaterialDofPage(job_id=job, artifact_checksum=checksum, step=query.step,
            rows=tuple(MaterialDofRow(index=i, node_id=receipt.dof_keys[i][0], dof=receipt.dof_keys[i][1],
                displacement=sample.displacements[i], support_action=sample.support_actions[i],
                constraint_action=sample.constraint_actions[i]) for i in range(query.offset, end)),
            next_offset=end if end < len(receipt.dof_keys) else None))

    def iterations(self, identity: AuthenticatedIdentity, project: UUID, job: UUID,
                   query: MaterialStateQuery) -> MaterialIterationPage:
        receipt, _, checksum = self._sample(identity, project, job, query)
        rows = tuple(v for v in receipt.raw.iterations if v.step == query.step)
        if query.offset > len(rows):
            raise BackendError("QUERY_INVALID", "Invalid material iteration offset")
        end = min(query.offset + query.limit, len(rows))
        return self._bounded(MaterialIterationPage(job_id=job, artifact_checksum=checksum, step=query.step,
            rows=rows[query.offset:end], next_offset=end if end < len(rows) else None))

    def layers(self, identity: AuthenticatedIdentity, project: UUID, job: UUID,
               query: MaterialLayerQuery) -> MaterialLayerPage:
        receipt, sample, checksum = self._sample(identity, project, job, query)
        if query.element_id not in {s.element_id for s in receipt.raw.settings.constitutive.shells}:
            raise BackendError("QUERY_INVALID", "Requested source shell has no frozen J2 layer assignment")
        rows = tuple(v for v in sample.constitutive if v.kind == "layer" and v.element_id == query.element_id)
        if query.offset > len(rows):
            raise BackendError("QUERY_INVALID", "Invalid source shell layer-state offset")
        end = min(query.offset + query.limit, len(rows))
        return self._bounded(MaterialLayerPage(job_id=job, artifact_checksum=checksum, step=query.step,
            element_id=query.element_id, rows=rows[query.offset:end], next_offset=end if end < len(rows) else None))
