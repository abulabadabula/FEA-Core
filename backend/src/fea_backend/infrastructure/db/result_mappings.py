"""Immutable result publication metadata, registered in the existing Base registry."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from fea_backend.infrastructure.db.base import Base, ProjectOwned


class ResultSetRow(ProjectOwned, Base):
    __tablename__ = "result_sets"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    job_id: Mapped[UUID] = mapped_column(Uuid)
    revision_id: Mapped[UUID] = mapped_column(Uuid)
    plan_id: Mapped[UUID] = mapped_column(Uuid)
    attempt_id: Mapped[UUID] = mapped_column(Uuid)
    fencing_token: Mapped[int] = mapped_column(BigInteger)
    quality: Mapped[str] = mapped_column(String(20))
    manifest_id: Mapped[UUID] = mapped_column(Uuid)
    fields_id: Mapped[UUID] = mapped_column(Uuid)
    raw_id: Mapped[UUID] = mapped_column(Uuid)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("job_id", name="uq_result_job"),
        UniqueConstraint("tenant_id", "project_id", "id", name="uq_result_scope"),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "revision_id", "job_id"],
            [
                "fea.analysis_jobs.tenant_id",
                "fea.analysis_jobs.project_id",
                "fea.analysis_jobs.revision_id",
                "fea.analysis_jobs.id",
            ],
            name="fk_result_job",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "revision_id", "plan_id"],
            [
                "fea.analysis_plans.tenant_id",
                "fea.analysis_plans.project_id",
                "fea.analysis_plans.revision_id",
                "fea.analysis_plans.id",
            ],
            name="fk_result_plan",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id", "job_id", "attempt_id"],
            [
                "fea.job_attempts.tenant_id",
                "fea.job_attempts.project_id",
                "fea.job_attempts.job_id",
                "fea.job_attempts.id",
            ],
            name="fk_result_attempt",
        ),
        *(
            ForeignKeyConstraint(
                ["tenant_id", "project_id", name],
                ["fea.artifacts.tenant_id", "fea.artifacts.project_id", "fea.artifacts.id"],
                name="fk_result_" + name,
            )
            for name in ("manifest_id", "fields_id", "raw_id")
        ),
        CheckConstraint("quality IN ('passed','warning') AND fencing_token>0", name="quality"),
        CheckConstraint(
            "(payload->>'result_id') IS NOT DISTINCT FROM id::text AND "
            "(payload->>'job_id') IS NOT DISTINCT FROM job_id::text AND "
            "(payload->>'quality') IS NOT DISTINCT FROM quality",
            name="payload",
        ),
    )
