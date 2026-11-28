"""Scoped run intentions. Job admission continues through the existing JobService."""

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from fea_backend.domain.analysis_runs import RunRequest
from fea_backend.domain.contracts import ProjectScope
from fea_backend.errors import BackendError


class PostgresRunRepository:
    def __init__(self, session: Session, scope: ProjectScope):
        self.session, self.scope = session, scope

    def for_job(self, job: UUID) -> UUID | None:
        return self.session.scalar(
            text(
                "SELECT id FROM fea.analysis_runs WHERE job_ids @> CAST(:ids AS jsonb) "
                "AND tenant_id=:tenant AND project_id=:project AND created_by=:owner LIMIT 1"
            ),
            {
                "ids": json.dumps([str(job)]),
                "tenant": self.scope.tenant_id,
                "project": self.scope.project_id,
                "owner": self.scope.principal_id,
            },
        )

    def get(self, run: UUID, *, lock: bool = False) -> dict[str, Any]:
        row = (
            self.session.execute(
                text(
                    "SELECT request,job_ids,paused,error_code FROM fea.analysis_runs "
                    "WHERE id=:id AND tenant_id=:tenant AND project_id=:project "
                    "AND created_by=:owner"
                    + (" FOR UPDATE" if lock else "")
                ),
                {
                    "id": run,
                    "tenant": self.scope.tenant_id,
                    "project": self.scope.project_id,
                    "owner": self.scope.principal_id,
                },
            )
            .mappings()
            .first()
        )
        if row is None:
            raise BackendError("RESOURCE_NOT_FOUND", "Run unavailable")
        return dict(row)

    def create(self, request: RunRequest) -> None:
        self.session.execute(
            text(
                "INSERT INTO fea.analysis_runs(id,tenant_id,project_id,created_by,request) "
                "VALUES(:id,:tenant,:project,:owner,CAST(:request AS jsonb)) "
                "ON CONFLICT(id) DO NOTHING"
            ),
            {
                "id": request.run_id,
                "tenant": self.scope.tenant_id,
                "project": self.scope.project_id,
                "owner": self.scope.principal_id,
                "request": request.model_dump_json(),
            },
        )
        if self.get(request.run_id)["request"] != request.model_dump(mode="json"):
            raise BackendError("IDEMPOTENCY_CONFLICT", "Run request differs")

    def attach(self, run: UUID, index: int, job: UUID) -> None:
        value = self.get(run, lock=True)
        ids = value["job_ids"]
        if index < len(ids):
            if ids[index] != str(job):
                raise BackendError("IDEMPOTENCY_CONFLICT", "Run task differs")
            return
        if index != len(ids):
            raise BackendError("RUN_ORDER_INVALID", "Run tasks must be admitted in order")
        self.session.execute(
            text("UPDATE fea.analysis_runs SET job_ids=CAST(:ids AS jsonb) WHERE id=:id"),
            {"id": run, "ids": json.dumps([*ids, str(job)])},
        )

    def pause(self, run: UUID, code: str | None) -> None:
        self.get(run, lock=True)
        self.session.execute(
            text("UPDATE fea.analysis_runs SET paused=:paused,error_code=:code WHERE id=:id"),
            {"id": run, "paused": code is not None, "code": code},
        )
