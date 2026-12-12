"""Allocate a project check number and persist its inputs in one transaction."""

from typing import cast
from uuid import UUID

from sqlalchemy import Table, bindparam, insert, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql.elements import ColumnElement

from fea_backend.domain.tool_checks import ToolCheck, ToolCheckInput, ToolCheckSummary
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.mappings import ToolCheckRow
from fea_backend.infrastructure.db.repositories import ScopedRepository

checks = cast(Table, ToolCheckRow.__table__)
summary_columns = tuple(checks.c[name] for name in ToolCheckSummary.model_fields)
detail_columns = (*summary_columns, checks.c.project_id, checks.c.input_version, checks.c.inputs)


class PostgresToolCheckRepository(ScopedRepository):
    def _project(self) -> tuple[ColumnElement[bool], ColumnElement[bool]]:
        return (
            checks.c.tenant_id == self.scope.tenant_id,
            checks.c.project_id == self.scope.project_id,
        )

    def list(self, limit: int, before: int | None) -> tuple[ToolCheckSummary, ...]:
        query = select(*summary_columns).where(*self._project())
        if before is not None:
            query = query.where(checks.c.number < before)
        rows = self.session.execute(query.order_by(checks.c.number.desc()).limit(limit)).mappings()
        return tuple(ToolCheckSummary.model_validate(row) for row in rows)

    def get(self, number: int) -> ToolCheck:
        row = (
            self.session.execute(
                select(*detail_columns).where(*self._project(), checks.c.number == number)
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise BackendError("RESOURCE_NOT_FOUND", "Check is unavailable")
        return ToolCheck.model_validate(row)

    def create(self, value: ToolCheckInput, request_id: UUID) -> ToolCheck:
        # Serialize issuance within this project, including concurrent retries.
        self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:project, 29401))"),
            {"project": str(self.scope.project_id)},
        )
        bound_inputs = bindparam("snapshot", value.inputs, type_=JSONB)
        row = (
            self.session.execute(
                select(
                    *detail_columns, (checks.c.inputs == bound_inputs).label("same_inputs")
                ).where(
                    *self._project(),
                    checks.c.created_by == self.scope.principal_id,
                    checks.c.request_id == request_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is not None:
            if not row["same_inputs"] or any(
                row[field] != getattr(value, field)
                for field in ("tool_id", "target_kind", "target_reference", "input_version")
            ):
                raise BackendError(
                    "IDEMPOTENCY_CONFLICT", "Request already saved with different inputs"
                )
            return ToolCheck.model_validate(
                {column.key: row[column.key] for column in detail_columns}
            )

        last = self.session.scalar(
            select(checks.c.number)
            .where(*self._project())
            .order_by(checks.c.number.desc())
            .limit(1)
        )
        saved = (
            self.session.execute(
                insert(checks)
                .values(
                    tenant_id=self.scope.tenant_id,
                    project_id=self.scope.project_id,
                    created_by=self.scope.principal_id,
                    request_id=request_id,
                    number=(last or 0) + 1,
                    **value.model_dump(),
                )
                .returning(*detail_columns)
            )
            .mappings()
            .one()
        )
        return ToolCheck.model_validate(saved)
