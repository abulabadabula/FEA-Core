"""M13 relational truth; historical DDL is frozen independently in migration 0006."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from fea_backend.infrastructure.db.base import Base, ProjectOwned


class AnalysisRunRow(ProjectOwned, Base):
    __tablename__ = "analysis_runs"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    created_by: Mapped[UUID] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    request: Mapped[dict[str, Any]] = mapped_column(JSONB)
    job_ids: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    paused: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    error_code: Mapped[str | None] = mapped_column(String(64))
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "project_id"], ["fea.projects.tenant_id", "fea.projects.id"]
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"], ["fea.memberships.tenant_id", "fea.memberships.user_id"]
        ),
        CheckConstraint(
            "jsonb_typeof(request)='object' AND octet_length(request::text)<=32768",
            name="request_size",
        ),
        CheckConstraint(
            "jsonb_typeof(job_ids)='array' AND jsonb_array_length(job_ids)<=5", name="job_ids_size"
        ),
        Index("analysis_runs_jobs", "job_ids", postgresql_using="gin"),
    )


class PlanRow(ProjectOwned, Base):
    __tablename__ = "analysis_plans"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    model_id: Mapped[UUID] = mapped_column(Uuid)
    revision_id: Mapped[UUID] = mapped_column(Uuid)
    created_by: Mapped[UUID] = mapped_column(Uuid)
    plan_hash: Mapped[str] = mapped_column(String(71))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "revision_id", "id", name="uq_plan_revision"),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "model_id", "revision_id"],
            [
                "fea.model_revisions.tenant_id",
                "fea.model_revisions.project_id",
                "fea.model_revisions.model_id",
                "fea.model_revisions.id",
            ],
            name="fk_plan_revision",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["fea.memberships.tenant_id", "fea.memberships.user_id"],
            name="fk_plan_creator",
        ),
        CheckConstraint("plan_hash ~ '^sha256:[a-f0-9]{64}$'", name="hash"),
        CheckConstraint(
            "payload->>'plan_id'=id::text AND payload->>'plan_hash'=plan_hash "
            "AND payload->>'revision_id'=revision_id::text",
            name="payload",
        ),
    )


class BudgetColumns:
    budget_ms: Mapped[int] = mapped_column(BigInteger)
    reserved_ms: Mapped[int] = mapped_column(BigInteger, server_default="0")
    spent_ms: Mapped[int] = mapped_column(BigInteger, server_default="0")
    active_count: Mapped[int] = mapped_column(Integer, server_default="0")
    open_count: Mapped[int] = mapped_column(Integer, server_default="0")
    active_memory_mib: Mapped[int] = mapped_column(Integer, server_default="0")
    concurrency_limit: Mapped[int] = mapped_column(Integer)
    memory_limit_mib: Mapped[int] = mapped_column(Integer)
    open_limit: Mapped[int] = mapped_column(Integer)
    last_claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def budget_checks() -> tuple[CheckConstraint, ...]:
    return (
        CheckConstraint(
            "budget_ms>0 AND reserved_ms>=0 AND spent_ms>=0 AND reserved_ms+spent_ms<=budget_ms",
            name="funds",
        ),
        CheckConstraint(
            "concurrency_limit>0 AND active_count>=0 AND active_count<=concurrency_limit",
            name="concurrency",
        ),
        CheckConstraint("open_limit>0 AND open_count>=0 AND open_count<=open_limit", name="open"),
        CheckConstraint(
            "memory_limit_mib>0 AND active_memory_mib>=0 AND active_memory_mib<=memory_limit_mib",
            name="memory",
        ),
    )


class TenantBudgetRow(BudgetColumns, Base):
    __tablename__ = "tenant_queue_budgets"
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("fea.tenants.id"), primary_key=True)
    __table_args__ = budget_checks()


class ProjectBudgetRow(BudgetColumns, ProjectOwned, Base):
    __tablename__ = "project_queue_budgets"
    tenant_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    __table_args__ = (
        *budget_checks(),
        ForeignKeyConstraint(
            ["tenant_id", "project_id"],
            ["fea.projects.tenant_id", "fea.projects.id"],
            name="fk_queue_budget_project",
        ),
    )


class JobRow(ProjectOwned, Base):
    __tablename__ = "analysis_jobs"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), server_default="analysis")
    task_payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    task_output: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    task_diagnostic: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    source_result_id: Mapped[UUID | None] = mapped_column(Uuid)
    source_job_id: Mapped[UUID | None] = mapped_column(Uuid)
    dependency_payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    revision_id: Mapped[UUID] = mapped_column(Uuid)
    plan_id: Mapped[UUID] = mapped_column(Uuid)
    plan_hash: Mapped[str] = mapped_column(String(71))
    created_by: Mapped[UUID] = mapped_column(Uuid)
    identity: Mapped[dict[str, Any]] = mapped_column(JSONB)
    key_hash: Mapped[str] = mapped_column(String(71))
    request_hash: Mapped[str] = mapped_column(String(71))
    resource_class: Mapped[str] = mapped_column(String(20))
    max_attempts: Mapped[int] = mapped_column(Integer)
    wall_ms: Mapped[int] = mapped_column(BigInteger)
    memory_mib: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(20), server_default="queued")
    phase: Mapped[str | None] = mapped_column(String(20))
    attempt_count: Mapped[int] = mapped_column(Integer, server_default="0")
    fencing_token: Mapped[int] = mapped_column(BigInteger, server_default="0")
    active_attempt_id: Mapped[UUID | None] = mapped_column(Uuid)
    event_sequence: Mapped[int] = mapped_column(BigInteger, server_default="0")
    reserved_ms: Mapped[int] = mapped_column(BigInteger)
    spent_ms: Mapped[int] = mapped_column(BigInteger, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(64))
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_id", "id", name="uq_jobs_scope"),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "source_result_id"],
            ["fea.result_sets.tenant_id", "fea.result_sets.project_id", "fea.result_sets.id"],
            name="fk_spectrum_parent",
            use_alter=True,
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "source_job_id"],
            ["fea.analysis_jobs.tenant_id", "fea.analysis_jobs.project_id", "fea.analysis_jobs.id"],
            name="fk_spectrum_export_source",
        ),
        UniqueConstraint("tenant_id", "project_id", "revision_id", "id", name="uq_jobs_revision"),
        UniqueConstraint("tenant_id", "project_id", "created_by", "key_hash", name="uq_job_key"),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "revision_id", "plan_id"],
            [
                "fea.analysis_plans.tenant_id",
                "fea.analysis_plans.project_id",
                "fea.analysis_plans.revision_id",
                "fea.analysis_plans.id",
            ],
            name="fk_job_plan",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["fea.memberships.tenant_id", "fea.memberships.user_id"],
            name="fk_job_creator",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "id", "active_attempt_id"],
            [
                "fea.job_attempts.tenant_id",
                "fea.job_attempts.project_id",
                "fea.job_attempts.job_id",
                "fea.job_attempts.id",
            ],
            name="fk_job_active_attempt",
            use_alter=True,
        ),
        CheckConstraint(
            "state IN ('queued','running','retry_wait','cancel_requested',"
            "'cancelled','failed','succeeded')",
            name="state",
        ),
        CheckConstraint(
            "resource_class IN ('interactive','batch') AND max_attempts BETWEEN 1 AND 3 "
            "AND attempt_count BETWEEN 0 AND max_attempts AND fencing_token=attempt_count "
            "AND wall_ms>0 AND memory_mib>0 AND reserved_ms>=0 AND spent_ms>=0 "
            "AND reserved_ms+spent_ms<=wall_ms*max_attempts",
            name="limits",
        ),
        CheckConstraint(
            "(state IN ('running','cancel_requested'))=(active_attempt_id IS NOT NULL) "
            "AND (state IN ('succeeded','failed','cancelled'))=(finished_at IS NOT NULL)",
            name="lifecycle",
        ),
        Index("ix_jobs_ready", "state", "available_at", "tenant_id", "project_id", "created_at"),
        Index("ix_jobs_history", "tenant_id", "project_id", "created_at", "id"),
    )


class AttemptRow(ProjectOwned, Base):
    __tablename__ = "job_attempts"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    job_id: Mapped[UUID] = mapped_column(Uuid)
    ordinal: Mapped[int] = mapped_column(Integer)
    fencing_token: Mapped[int] = mapped_column(BigInteger)
    worker_id: Mapped[UUID] = mapped_column(Uuid)
    state: Mapped[str] = mapped_column(String(20))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lease_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    charged_ms: Mapped[int] = mapped_column(BigInteger, server_default="0")
    error_code: Mapped[str | None] = mapped_column(String(64))
    __table_args__ = (
        Index("ix_attempts_lease", "state", "lease_expires_at", "id"),
        UniqueConstraint("tenant_id", "project_id", "job_id", "id", name="uq_attempt_scope"),
        UniqueConstraint("job_id", "ordinal", name="uq_attempt_ordinal"),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "job_id"],
            ["fea.analysis_jobs.tenant_id", "fea.analysis_jobs.project_id", "fea.analysis_jobs.id"],
            name="fk_attempt_job",
        ),
        CheckConstraint(
            "ordinal>0 AND fencing_token=ordinal AND charged_ms>=0 "
            "AND lease_expires_at<=deadline_at AND started_at<deadline_at",
            name="limits",
        ),
        CheckConstraint(
            "state IN ('running','failed','expired','cancelled','succeeded') "
            "AND (state='running')=(finished_at IS NULL)",
            name="state",
        ),
    )


class EventRow(ProjectOwned, Base):
    __tablename__ = "job_events"
    job_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    sequence: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    attempt_id: Mapped[UUID | None] = mapped_column(Uuid)
    state: Mapped[str] = mapped_column(String(20))
    phase: Mapped[str | None] = mapped_column(String(20))
    code: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "job_id"],
            ["fea.analysis_jobs.tenant_id", "fea.analysis_jobs.project_id", "fea.analysis_jobs.id"],
            name="fk_event_job",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "job_id", "attempt_id"],
            [
                "fea.job_attempts.tenant_id",
                "fea.job_attempts.project_id",
                "fea.job_attempts.job_id",
                "fea.job_attempts.id",
            ],
            name="fk_event_attempt",
        ),
        CheckConstraint("sequence>0 AND code ~ '^[A-Z][A-Z0-9_]{0,63}$'", name="sequence"),
    )


class LedgerRow(ProjectOwned, Base):
    __tablename__ = "queue_budget_ledger"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    job_id: Mapped[UUID] = mapped_column(Uuid)
    attempt_id: Mapped[UUID | None] = mapped_column(Uuid)
    code: Mapped[str] = mapped_column(String(20))
    reserved_delta_ms: Mapped[int] = mapped_column(BigInteger)
    spent_delta_ms: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "job_id"],
            ["fea.analysis_jobs.tenant_id", "fea.analysis_jobs.project_id", "fea.analysis_jobs.id"],
            name="fk_ledger_job",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "job_id", "attempt_id"],
            [
                "fea.job_attempts.tenant_id",
                "fea.job_attempts.project_id",
                "fea.job_attempts.job_id",
                "fea.job_attempts.id",
            ],
            name="fk_ledger_attempt",
        ),
        CheckConstraint(
            "code IN ('RESERVE','CHARGE','REFUND') AND spent_delta_ms>=0", name="entry"
        ),
    )
