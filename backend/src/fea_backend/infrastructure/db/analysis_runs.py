"""Scoped run intentions. Job admission continues through the existing JobService."""

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from fea_backend.domain.analysis_runs import LOGIN_CLEANED, LOGIN_CLEANUP_PENDING, RunRequest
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

    def model_recovery_candidates(self, model: UUID) -> tuple[UUID, ...]:
        return tuple(self.session.scalars(text("""
            SELECT r.id FROM fea.analysis_runs r
            JOIN fea.model_revisions v ON v.id=(r.request->>'revision_id')::uuid
              AND v.tenant_id=r.tenant_id AND v.project_id=r.project_id AND v.model_id=:model
            LEFT JOIN fea.analysis_jobs j ON j.id=(r.job_ids->>-1)::uuid
              AND j.tenant_id=r.tenant_id AND j.project_id=r.project_id
              AND j.created_by=r.created_by
            LEFT JOIN fea.job_attempts a ON a.id=j.active_attempt_id AND a.job_id=j.id
              AND a.tenant_id=r.tenant_id AND a.project_id=r.project_id
            WHERE r.tenant_id=:tenant AND r.project_id=:project AND r.created_by=:owner
              AND (r.error_code IN (:pending,:cleaned) OR j.state='failed'
                OR (r.error_code='PLAN_EXPIRED'
                  AND jsonb_array_length(r.job_ids)<jsonb_array_length(r.request->'entries'))
                OR (j.state IN ('running','cancel_requested')
                  AND a.lease_expires_at<=clock_timestamp())
                OR (j.state IN ('queued','retry_wait')
                  AND j.available_at<=clock_timestamp()
                    - CASE WHEN r.paused THEN interval '120 seconds'
                      ELSE interval '15 minutes' END))
            ORDER BY (r.error_code IS NOT DISTINCT FROM :cleaned),r.created_at DESC,r.id
            LIMIT 5
        """), {
            "model": model, "tenant": self.scope.tenant_id, "project": self.scope.project_id,
            "owner": self.scope.principal_id, "pending": LOGIN_CLEANUP_PENDING,
            "cleaned": LOGIN_CLEANED,
        }))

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
