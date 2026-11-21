import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fea_backend.application.model_commands.commands import (
    changes,
    checks,
    execute,
    protected_changes,
)
from fea_backend.application.model_commands.templates import expand
from fea_backend.application.models.service import ModelService, etag, require_etag
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.proposals import (
    ModelProposal,
    ProposalContent,
    ProposalRequest,
    proposal_digest,
)
from fea_backend.domain.publication import Publication, ReadinessReport
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.serialization import canonical_bytes, content_hash, digest
from fea_backend.errors import BackendError


class ProposalService:
    def __init__(self, models: ModelService) -> None:
        self.models = models
        self.authorization, self.work = models.authorization, models.work

    def require_available(self, identity: AuthenticatedIdentity, project: UUID) -> None:
        scope = self.authorization.require(identity, project, "model:read")[1]
        with self.work(scope) as uow:
            if not uow.proposals.available():
                raise BackendError(
                    "MODEL_COMMANDS_UNAVAILABLE", "Migrate and grant proposal tables first"
                )

    def get(self, identity: AuthenticatedIdentity, project: UUID, proposal: UUID) -> ModelProposal:
        scope = self.authorization.require(identity, project, "model:read")[1]
        with self.work(scope) as uow:
            return uow.proposals.get(proposal)

    def create(
        self,
        identity: AuthenticatedIdentity,
        project: UUID,
        branch_id: UUID,
        request: ProposalRequest,
    ) -> ModelProposal:
        scope = self.authorization.require(identity, project, "model:write")[1]
        with self.work(scope) as uow:
            branch = uow.branches.get(branch_id)
            require_etag(request.expected_head_etag, "branch", branch_id, branch.version)
            if branch.head_revision_id != request.base_revision_id:
                raise BackendError("PRECONDITION_FAILED", "Proposal base is no longer head")
            base = uow.revisions.get(scope, request.base_revision_id)
            if uow.revisions.describe(base.revision_id).model_id != branch.model_id:
                raise BackendError("RESOURCE_NOT_FOUND", "Base revision is unavailable")
            before = CanonicalModel.model_validate(json.loads(base.canonical_json)["model"])
            source_profile = "proposal-canonical/1"
            if request.restore_revision_id is not None:
                target = uow.revisions.get(scope, request.restore_revision_id)
                target_meta = uow.revisions.describe(target.revision_id)
                if target_meta.model_id != branch.model_id:
                    raise BackendError("RESOURCE_NOT_FOUND", "Restore revision is unavailable")
                candidate = CanonicalModel.model_validate(
                    json.loads(target.canonical_json)["model"]
                )
                source, source_profile = (
                    target.source_json.decode("utf-8"),
                    target_meta.source_profile,
                )
            else:
                candidate = expand(before, request.template) if request.template else before
                candidate = execute(candidate, request.commands)
                candidate = CanonicalModel.model_validate(
                    json.loads(canonical_bytes(candidate))["model"]
                )
                source = json.dumps(
                    {
                        "canonicalizer": "fea-proposal-source/1",
                        "model": candidate.model_dump(mode="json"),
                        "library": json.loads(base.source_json).get("library", {}),
                        "base_source_hash": base.source_hash,
                    },
                    sort_keys=True,
                    allow_nan=False,
                    separators=(",", ":"),
                )
            if len(source.encode("utf-8")) > 10485760:
                raise BackendError("INPUT_TOO_LARGE", "Candidate source byte budget exceeded")
            if candidate.dimension != before.dimension:
                raise BackendError("DIMENSION_INVALID", "Proposal changes model dimension")
            diff = changes(before, candidate)
            issues, repairs = checks(candidate)
            if not any(i.severity == "error" for i in issues) and self.models.validator:
                issues += self.models.validator.validate(candidate)
            if self.models.validator is None:
                raise BackendError("DEEP_VALIDATION_UNAVAILABLE", "A real validator is required")
            content = ProposalContent(
                proposal_id=uuid4(),
                tenant_id=scope.tenant_id,
                project_id=project,
                model_id=branch.model_id,
                branch_id=branch_id,
                created_by=scope.principal_id,
                created_at=datetime.now(UTC),
                request=request,
                base_content_hash=base.content_hash,
                candidate=candidate,
                candidate_hash=content_hash(candidate),
                source_document=source,
                source_profile=source_profile,
                diff=diff,
                protected_domains=protected_changes(before, diff),
                issues=issues,
                repair_commands=repairs,
                validator_version="model-commands/1+" + self.models.validator.version,
            )
            proposal = ModelProposal(**content.model_dump(), proposal_hash=proposal_digest(content))
            result = uow.proposals.add(proposal)
            uow.commit()
            return result

    def apply(
        self,
        identity: AuthenticatedIdentity,
        project: UUID,
        proposal_id: UUID,
        if_match: str | None,
        key: str,
    ) -> Publication:
        scope = self.authorization.revalidate(identity, project, "proposal:apply")[1]
        self.authorization.revalidate(identity, project, "model:write")
        reviewed = self.get(identity, project, proposal_id)
        if reviewed.protected_domains:
            self.authorization.revalidate(identity, project, "project:manage")
        if not key or len(key) > 200 or not key.isascii() or any(ord(v) < 33 for v in key):
            raise BackendError("IDEMPOTENCY_KEY_INVALID", "Bounded printable ASCII key required")
        with self.work(scope) as uow:
            proposal = uow.proposals.lock(proposal_id)
            if if_match is None:
                raise BackendError("PRECONDITION_REQUIRED", "Proposal's strong ETag required")
            if if_match != proposal.request.expected_head_etag:
                raise BackendError("PRECONDITION_FAILED", "Apply must match reviewed ETag")
            base = uow.revisions.get(scope, proposal.request.base_revision_id)
            before = CanonicalModel.model_validate(json.loads(base.canonical_json)["model"])
            diff = changes(before, proposal.candidate)
            protected = protected_changes(before, diff)
            if (
                diff != proposal.diff
                or base.content_hash != proposal.base_content_hash
                or protected != proposal.protected_domains
            ):
                raise BackendError("PROPOSAL_INTEGRITY_INVALID", "Reviewed candidate differs")
            key_hash = digest(key.encode())
            replay = uow.proposals.replay(proposal_id, key_hash)
            if replay is not None:
                return replay
            branch = uow.branches.get(proposal.branch_id)
            require_etag(if_match, "branch", branch.branch_id, branch.version)
            if branch.head_revision_id != proposal.request.base_revision_id:
                raise BackendError("PRECONDITION_FAILED", "Head changed after review")
            issues, _ = checks(proposal.candidate)
            if self.models.validator is None:
                raise BackendError("DEEP_VALIDATION_UNAVAILABLE", "A real validator is required")
            if not any(i.severity == "error" for i in issues):
                issues += self.models.validator.validate(proposal.candidate)
            if any(i.severity == "error" for i in issues):
                raise BackendError(
                    "PROPOSAL_VALIDATION_INVALID", "Resolve candidate errors before application"
                )
            report = ReadinessReport(
                validator_version=proposal.validator_version,
                content_hash=proposal.candidate_hash,
                checked_at=datetime.now(UTC),
                structurally_valid=True,
                deep_validation="checked",
                issues=issues,
            )
            revision = uow.revisions.add(
                proposal.model_id,
                proposal.branch_id,
                proposal.source_document.encode(),
                proposal.candidate,
                source_profile=proposal.source_profile,
                base_revision_id=base.revision_id,
                publication_metadata={
                    "validation": report.model_dump(mode="json"),
                    "provenance": {
                        "proposal_id": str(proposal_id),
                        "proposal_hash": proposal.proposal_hash,
                        "publication_version": "proposal-apply/1",
                    },
                },
            )
            branch = uow.branches.compare_and_set_head(
                branch.branch_id, branch.version, base.revision_id, revision.revision_id
            )
            result = Publication(
                revision=uow.revisions.describe(revision.revision_id),
                branch=branch,
                etag=etag("branch", branch.branch_id, branch.version),
            )
            uow.proposals.record(proposal, key_hash, result)
            uow.commit()
            return result
