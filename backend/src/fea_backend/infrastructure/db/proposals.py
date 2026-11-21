"""Proposals share the existing scoped transaction, revision repository and CAS head."""

import json
from uuid import UUID

from sqlalchemy import select, text

from fea_backend.domain.proposals import ModelProposal, proposal_digest
from fea_backend.domain.publication import Publication
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.mappings import ModelProposalRow, ProposalApplicationRow
from fea_backend.infrastructure.db.repositories import ScopedRepository


class PostgresProposalRepository(ScopedRepository):
    def available(self) -> bool:
        return bool(
            self.session.scalar(
                text("""SELECT bool_and(
            name IS NOT NULL AND has_table_privilege(current_user,name,'SELECT')
            AND has_table_privilege(current_user,name,'INSERT'))
            FROM (VALUES (to_regclass('fea.model_proposals')),
                         (to_regclass('fea.proposal_applications'))) AS targets(name)""")
            )
        )

    def add(self, proposal: ModelProposal) -> ModelProposal:
        if (proposal.tenant_id, proposal.project_id, proposal.created_by) != (
            self.scope.tenant_id,
            self.scope.project_id,
            self.scope.principal_id,
        ):
            raise BackendError("SCOPE_MISMATCH", "Proposal scope differs")
        if len(proposal.model_dump_json().encode()) > 33554432:
            raise BackendError("INPUT_TOO_LARGE", "Proposal byte budget exceeded")
        self.session.add(
            ModelProposalRow(
                id=proposal.proposal_id,
                model_id=proposal.model_id,
                branch_id=proposal.branch_id,
                base_revision_id=proposal.request.base_revision_id,
                created_by=proposal.created_by,
                created_at=proposal.created_at,
                proposal_hash=proposal.proposal_hash,
                payload=json.loads(proposal.model_dump_json()),
                **self.ownership(),
            )
        )
        self.session.flush()
        return self.get(proposal.proposal_id)

    def get(self, proposal_id: UUID) -> ModelProposal:
        row = self.session.scalar(
            select(ModelProposalRow).filter_by(id=proposal_id, **self.ownership())
        )
        if row is None:
            raise self.not_found()
        value = ModelProposal.model_validate(row.payload)
        if (
            (
                value.proposal_id,
                value.tenant_id,
                value.project_id,
                value.model_id,
                value.branch_id,
                value.request.base_revision_id,
                value.created_by,
                value.created_at,
            )
            != (
                row.id,
                row.tenant_id,
                row.project_id,
                row.model_id,
                row.branch_id,
                row.base_revision_id,
                row.created_by,
                row.created_at,
            )
            or proposal_digest(value) != row.proposal_hash
            or value.proposal_hash != row.proposal_hash
            or content_hash(value.candidate) != value.candidate_hash
        ):
            raise BackendError("PROPOSAL_INTEGRITY_INVALID", "Proposal checksum or scope differs")
        return value

    def lock(self, proposal_id: UUID) -> ModelProposal:
        self.get(proposal_id)
        self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
            dict(key=f"proposal:{self.scope.tenant_id}:{self.scope.project_id}:{proposal_id}"),
        )
        return self.get(proposal_id)

    def replay(self, proposal_id: UUID, key_hash: str) -> Publication | None:
        row = self.session.scalar(
            select(ProposalApplicationRow).filter_by(proposal_id=proposal_id, **self.ownership())
        )
        if row is not None:
            if row.key_hash != key_hash or row.applied_by != self.scope.principal_id:
                raise BackendError(
                    "IDEMPOTENCY_CONFLICT", "Proposal already applied by another request"
                )
            return Publication.model_validate(row.payload)
        reused = self.session.scalar(
            select(ProposalApplicationRow).filter_by(
                applied_by=self.scope.principal_id, key_hash=key_hash, **self.ownership()
            )
        )
        if reused is not None:
            raise BackendError("IDEMPOTENCY_CONFLICT", "Key belongs to another proposal")
        return None

    def record(self, proposal: ModelProposal, key_hash: str, result: Publication) -> None:
        self.session.add(
            ProposalApplicationRow(
                proposal_id=proposal.proposal_id,
                model_id=proposal.model_id,
                revision_id=result.revision.revision_id,
                applied_by=self.scope.principal_id,
                key_hash=key_hash,
                payload=json.loads(result.model_dump_json()),
                **self.ownership(),
            )
        )
        self.session.flush()
