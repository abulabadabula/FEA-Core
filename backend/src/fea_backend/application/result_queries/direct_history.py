"""Authorized hinge path review and bounded direct-history queries; no FE assembly/solve in HTTP."""

import json
import re
from datetime import UTC, datetime
from uuid import UUID

from fea_backend.application.analysis_plans.planner import plan_hash
from fea_backend.application.jobs.service import JobService
from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.domain.jobs import JobOptions
from fea_backend.domain.models import CanonicalModel, Issue
from fea_backend.domain.direct_history_task import (
    FrozenDirectTask, DirectRequest, DirectReview, DirectSubmission, DirectStatus,
    DirectMetadata, DirectStoredBlock, DirectChannelQuery, DirectChannelPage, DirectChannelRow,
    DirectPeakQuery, DirectPeak, DirectHingeQuery, DirectHingePage,
    DirectMotionQuery, DirectMotionPage, DirectMotionFrame,
)
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.serialization import contract_hash, digest
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import source_hash


class DirectService:
    def __init__(self, jobs: JobService, artifacts: ArtifactService):
        self.jobs, self.artifacts = jobs, artifacts

    def review(self, identity: AuthenticatedIdentity, project: UUID, plan_id: UUID,
               request: DirectRequest) -> DirectReview:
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
            raise BackendError("PLAN_EXPIRED", "Create a fresh input scope before direct-history review")
        source = CanonicalModel.model_validate(json.loads(snapshot.canonical_json)["model"])
        issues = []
        def issue(code, message, pointer="", ids=()):
            issues.append(Issue(code=code, message=message, pointer=pointer, entity_ids=ids,
                                stage="capability", severity="error"))
        settings = request.definition.settings
        if source.dimension != 3 or plan.request.kind != "linear_static" or not plan.solver.engine.startswith("native-"):
            issue("DIRECT_HISTORY_INPUT_PLAN_UNSUPPORTED", "A frozen native3D static model/load scope is required")
        if execution.settings.compiler.constraint_policy != "spatial_rigid_3d":
            issue("DIRECT_HISTORY_CONSTRAINT_UNSUPPORTED", "Spatial rigid constraint reduction is required")
        if execution.mesh is not None:
            issue("DIRECT_HISTORY_MESH_UNSUPPORTED", "This material subset requires original source topology")
        if not 2 <= len(source.nodes) <= 1000 or not 1 <= len(source.elements) <= 1000:
            issue("DIRECT_HISTORY_RESOURCE_LIMIT", "Require 2 to 1000 original nodes and 1 to 1000 members")
        for prescribed in execution.settings.compiler.prescribed_displacements:
            if prescribed.value != 0:
                issue("DIRECT_HISTORY_MOVEMENT_UNSUPPORTED", "Nonzero prescribed movements are unsupported",
                      "/settings/compiler/prescribed_displacements", (prescribed.node_id,))
        elements = {e.id: e for e in source.elements}
        for index, element in enumerate(source.elements):
            if element.kind != "frame3d" or element.formulation != "euler_bernoulli":
                issue("DIRECT_HISTORY_MEMBER_UNSUPPORTED", "The current production subset requires a whole-model EB frame formulation",
                      f"/elements/{index}", (element.id,))
        for index, hinge in enumerate(settings.constitutive.hinges):
            element = elements.get(hinge.element_id)
            if (element is None or element.kind != "frame3d" or element.releases_i or element.releases_j
                    or element.end_geometry is not None or element.stiffness_modifiers is not None):
                issue("DIRECT_HISTORY_HINGE_MEMBER_UNSUPPORTED", "Hinges require an existing unreleased, unmodified source frame without end regions",
                      f"/definition/settings/constitutive/hinges/{index}", (hinge.element_id,))
        nodes = {n.id for n in source.nodes}
        patterns = {p.id for p in source.load_patterns}
        for index, lump in enumerate(settings.mass.nodal):
            if lump.node_id not in nodes:
                issue("DIRECT_HISTORY_MASS_NODE_MISSING", "Nodal mass requires an existing source node",
                      f"/definition/settings/mass/nodal/{index}", (lump.node_id,))
        for index, pattern in enumerate(settings.mass.load_patterns):
            if pattern.pattern_id not in patterns:
                issue("DIRECT_HISTORY_MASS_PATTERN_MISSING", "Load-derived mass requires an existing source pattern",
                      f"/definition/settings/mass/load_patterns/{index}", (pattern.pattern_id,))
        if settings.mass.element_self_mass:
            materials = {m.id: m for m in source.materials}
            sections = {section.id: section for section in source.sections}
            for index, element in enumerate(source.elements):
                section = sections.get(element.section_id)
                material = materials.get(section.material_id) if section is not None else None
                if material is None or material.mass_density is None or material.mass_density <= 0:
                    issue("DIRECT_HISTORY_DENSITY_REQUIRED", "Explicit positive source material density is required for self mass",
                          f"/elements/{index}", (element.id,))
        duration = settings.grid.dt * settings.grid.steps
        for index, excitation in enumerate(settings.grid.excitations):
            points = excitation.function.points
            if excitation.extrapolation == "reject" and (points[0][0] > 0 or points[-1][0] < duration):
                issue("HISTORY_TIME_RANGE", "Record must cover the full internal time interval or explicitly use zero extrapolation",
                      f"/definition/settings/grid/excitations/{index}")
        if settings.grid.steps * settings.newton.max_iterations > 100000:
            issue("DIRECT_HISTORY_RESOURCE_LIMIT", "Internal Newton history exceeds100000 iterations", "/definition/settings/grid")
        policy = self.jobs.plans.limits(scope.tenant_id)
        if (request.wall_time_seconds > min(execution.budgets.wall_time_seconds, policy.wall_time_seconds)
                or request.memory_mib > min(execution.budgets.memory_mib, policy.memory_mib)):
            issue("PLAN_LIMITS_CHANGED", "Direct-history resources exceed reviewed/current policy")
        if issues:
            return DirectReview(task=None, review_hash=None, issues=tuple(issues))
        task = FrozenDirectTask(source_plan_id=plan_id, source_plan_hash=plan.plan_hash,
            revision_id=plan.revision_id, compiled_hash=execution.compiled_hash,
            runtime_source_hash=source_hash(), **request.model_dump())
        return DirectReview(task=task, review_hash=contract_hash(task))

    def submit(self, identity: AuthenticatedIdentity, project: UUID, plan_id: UUID,
               body: DirectSubmission, key: str) -> DirectStatus:
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        self.jobs.authorization.revalidate(identity, project, "model:read")
        if body.task.source_plan_id != plan_id:
            raise BackendError("DIRECT_HISTORY_REVIEW_CONFLICT", "Task plan differs from submission URL")
        if re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", key) is None:
            raise BackendError("IDEMPOTENCY_KEY_INVALID", "Opaque idempotency key required")
        key_hash, request_hash = digest(("direct-history:" + key).encode()), contract_hash(body)
        with self.jobs.work(scope) as uow:
            previous = uow.jobs.idempotent(key_hash, request_hash)
        if previous is not None:
            return self.status(identity, project, previous.job_id)
        request = DirectRequest(definition=body.task.definition, wall_time_seconds=body.task.wall_time_seconds,
                               memory_mib=body.task.memory_mib)
        review = self.review(identity, project, plan_id, request)
        if review.task != body.task or review.review_hash != body.expected_review_hash or review.issues:
            raise BackendError("DIRECT_HISTORY_REVIEW_CONFLICT", "Review the complete Direct-history scope/settings again")
        scope = self.jobs.authorization.revalidate(identity, project, "analysis:submit")[1]
        self.jobs.authorization.revalidate(identity, project, "model:read")
        with self.jobs.work(scope) as uow:
            plan = uow.plans.get(scope, plan_id)
            job = uow.jobs.submit(plan, identity, key_hash, request_hash, JobOptions(max_attempts=1),
                self.jobs.policy, direct_history=body.task, require_unexpired_plan=True)
            uow.commit()
        return self.status(identity, project, job.job_id)

    def status(self, identity: AuthenticatedIdentity, project: UUID, job: UUID) -> DirectStatus:
        scope = self.jobs.authorization.revalidate(identity, project, "results:read")[1]
        with self.jobs.work(scope) as uow:
            return uow.jobs.direct_history_status(job)

    def _output(self, identity, project, job):
        status = self.status(identity, project, job)
        if status.job.state != "succeeded" or status.output is None:
            raise BackendError("DIRECT_HISTORY_RESULT_NOT_READY", "Direct history has no published result")
        if contract_hash(status.source) != status.output.task_hash:
            raise BackendError("DIRECT_HISTORY_OUTPUT_INVALID", "Frozen direct task hash differs")
        return status

    def _range(self, identity, project, status, reference):
        return self.artifacts.read_history_range(identity, project, status.output.artifact,
            offset=reference.offset, length=reference.length, checksum=reference.checksum)

    def metadata(self, identity: AuthenticatedIdentity, project: UUID, job: UUID) -> DirectMetadata:
        status = self._output(identity, project, job)
        try:
            value = DirectMetadata.model_validate_json(self._range(identity, project, status, status.output.index.metadata))
        except ValueError as exc:
            raise BackendError("DIRECT_HISTORY_OUTPUT_INVALID", "Invalid direct metadata") from exc
        grid = status.source.definition.settings.grid
        n = len(value.dof_keys)
        extrema = (value.displacement_extrema, value.internal_step_extrema.velocities,
                   value.internal_step_extrema.relative_accelerations, value.internal_step_extrema.absolute_accelerations)
        if (value.source != status.source or value.receipt_hash != status.output.receipt_hash
                or value.dependency_hash != status.output.dependency_hash or value.quality != status.output.quality
                or value.quality.committed_steps != grid.steps + 1
                or value.quality.maximum_dynamic_residual > status.source.definition.settings.newton.force_tolerance
                or value.sample_count != sum(b.sample_count for b in status.output.index.blocks)
                or len(value.step_iterations) != grid.steps or len(set(value.dof_keys)) != n
                or any(v > status.source.definition.settings.newton.max_iterations for v in value.step_iterations)
                or any(len(getattr(e, k)) != n for e in extrema for k in type(e).model_fields)):
            raise BackendError("DIRECT_HISTORY_OUTPUT_INVALID", "Direct metadata binding/dimensions differ")
        self._output(identity, project, job)
        return value

    def _block(self, identity, project, status, reference):
        try:
            value = DirectStoredBlock.model_validate_json(self._range(identity, project, status, reference))
        except ValueError as exc:
            raise BackendError("DIRECT_HISTORY_OUTPUT_INVALID", "Invalid stored direct state block") from exc
        grid = status.source.definition.settings.grid
        if value.sample_offset != reference.sample_offset or len(value.samples) != reference.sample_count:
            raise BackendError("DIRECT_HISTORY_OUTPUT_INVALID", "Stored direct block range differs")
        for i, sample in enumerate(value.samples):
            step = min((value.sample_offset + i) * grid.output_stride, grid.steps)
            if sample.step != step or sample.time != step * grid.dt:
                raise BackendError("DIRECT_HISTORY_OUTPUT_INVALID", "Stored direct sample schedule differs")
        return value

    def _finish(self, identity, project, job, status, page):
        if len(page.model_dump_json().encode()) > 2097152:
            raise BackendError("QUERY_TOO_LARGE", "Direct page exceeds2MiB")
        current = self._output(identity, project, job)
        if current.output != status.output:
            raise BackendError("DIRECT_HISTORY_OUTPUT_INVALID", "Published direct output changed")
        return page

    def channel(self, identity: AuthenticatedIdentity, project: UUID, job: UUID,
                query: DirectChannelQuery) -> DirectChannelPage:
        status = self._output(identity, project, job)
        metadata = self.metadata(identity, project, job)
        try:
            entity = metadata.dof_keys.index((query.node_id, query.dof))
        except ValueError as exc:
            raise BackendError("QUERY_INVALID", "Unknown direct source DOF") from exc
        if query.offset > metadata.sample_count:
            raise BackendError("QUERY_INVALID", "Invalid direct sample offset")
        end = min(query.offset + query.limit, metadata.sample_count)
        ranges = [b for b in status.output.index.blocks if b.sample_offset < end and b.sample_offset + b.sample_count > query.offset]
        if len(ranges) > 64 or sum(b.length for b in ranges) + status.output.index.metadata.length > 8388608:
            raise BackendError("QUERY_TOO_LARGE", "Direct query exceeds64 windows/8MiB; reduce limit")
        rows = []
        for reference in ranges:
            block = self._block(identity, project, status, reference)
            for i, sample in enumerate(block.samples):
                if query.offset <= block.sample_offset + i < end:
                    values = getattr(sample, query.field)
                    if len(values) != len(metadata.dof_keys):
                        raise BackendError("DIRECT_HISTORY_OUTPUT_INVALID", "Stored source DOF dimensions differ")
                    rows.append(DirectChannelRow(step=sample.step, time=sample.time, value=values[entity]))
        return self._finish(identity, project, job, status, DirectChannelPage(job_id=job,
            artifact_checksum=status.output.artifact.checksum, node_id=query.node_id, dof=query.dof,
            field=query.field, rows=tuple(rows), next_offset=end if end < metadata.sample_count else None))

    def peak(self, identity: AuthenticatedIdentity, project: UUID, job: UUID,
             query: DirectPeakQuery) -> DirectPeak:
        status = self._output(identity, project, job)
        metadata = self.metadata(identity, project, job)
        try:
            entity = metadata.dof_keys.index((query.node_id, query.dof))
        except ValueError as exc:
            raise BackendError("QUERY_INVALID", "Unknown direct source DOF") from exc
        extrema = metadata.displacement_extrema if query.field == "displacements" else getattr(metadata.internal_step_extrema, query.field)
        return self._finish(identity, project, job, status, DirectPeak(job_id=job,
            artifact_checksum=status.output.artifact.checksum, query=query,
            minimum=extrema.minima[entity], maximum=extrema.maxima[entity],
            minimum_step=extrema.minimum_internal_steps[entity], maximum_step=extrema.maximum_internal_steps[entity],
            minimum_time=extrema.minimum_internal_times[entity], maximum_time=extrema.maximum_internal_times[entity]))

    def hinges(self, identity: AuthenticatedIdentity, project: UUID, job: UUID,
               query: DirectHingeQuery) -> DirectHingePage:
        status = self._output(identity, project, job)
        reference = next((b for b in status.output.index.blocks if b.sample_offset <= query.sample_index < b.sample_offset + b.sample_count), None)
        if reference is None:
            raise BackendError("QUERY_INVALID", "Unknown stored direct sample")
        block = self._block(identity, project, status, reference)
        sample = block.samples[query.sample_index - reference.sample_offset]
        if query.offset > len(sample.constitutive):
            raise BackendError("QUERY_INVALID", "Invalid direct hinge offset")
        end = min(query.offset + query.limit, len(sample.constitutive))
        return self._finish(identity, project, job, status, DirectHingePage(job_id=job,
            artifact_checksum=status.output.artifact.checksum, sample_index=query.sample_index,
            step=sample.step, time=sample.time, rows=sample.constitutive[query.offset:end],
            next_offset=end if end < len(sample.constitutive) else None))

    def motion(self, identity: AuthenticatedIdentity, project: UUID, job: UUID,
               query: DirectMotionQuery) -> DirectMotionPage:
        status = self._output(identity, project, job)
        metadata = self.metadata(identity, project, job)
        if metadata.geometry is None:
            raise BackendError("DIRECT_GEOMETRY_UNAVAILABLE", "This historical artifact has no frozen motion geometry")
        if query.offset > metadata.sample_count:
            raise BackendError("QUERY_INVALID", "Invalid direct motion offset")
        end = min(query.offset + query.limit, metadata.sample_count)
        ranges = [b for b in status.output.index.blocks if b.sample_offset < end and b.sample_offset + b.sample_count > query.offset]
        if len(ranges) > 64 or sum(b.length for b in ranges) + status.output.index.metadata.length > 8388608:
            raise BackendError("QUERY_TOO_LARGE", "Direct motion exceeds64 windows/8MiB; reduce limit")
        frames = []
        for reference in ranges:
            block = self._block(identity, project, status, reference)
            for i, sample in enumerate(block.samples):
                index = block.sample_offset + i
                if query.offset <= index < end:
                    if len(sample.displacements) != len(metadata.dof_keys):
                        raise BackendError("DIRECT_HISTORY_OUTPUT_INVALID", "Direct motion DOF dimensions differ")
                    frames.append(DirectMotionFrame(sample_index=index, step=sample.step, time=sample.time,
                        translations=tuple(tuple(sample.displacements[j] for j in n.translation_indices)
                                           for n in metadata.geometry.nodes)))
        return self._finish(identity, project, job, status, DirectMotionPage(job_id=job,
            artifact_checksum=status.output.artifact.checksum, revision_id=status.source.revision_id,
            frames=tuple(frames), next_offset=end if end < metadata.sample_count else None))
