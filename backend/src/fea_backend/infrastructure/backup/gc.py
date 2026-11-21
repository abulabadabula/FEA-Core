"""Conservative scoped orphan GC: no published/raw result purge or directory removal."""

from pathlib import Path
from uuid import UUID

from sqlalchemy import Engine, text

from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.local import LocalArtifactStore
from fea_backend.infrastructure.backup.common import audit, maintenance


def collect(
    engine: Engine,
    root: Path,
    tenant: UUID,
    project: UUID,
    *,
    apply: bool = False,
    older_hours: int = 24,
    limit: int = 100,
) -> dict[str, object]:
    if not 24 <= older_hours <= 87600 or not 1 <= limit <= 1000:
        raise BackendError(
            "RETENTION_POLICY_INVALID", "Bounded batch and at least 24h retention required"
        )
    store = LocalArtifactStore(root)
    with maintenance(engine, require_quiet=False) as conn:
        if not conn.scalar(
            text(
                "SELECT EXISTS(SELECT 1 FROM fea.projects WHERE id=:project AND tenant_id=:tenant)"
            ),
            dict(project=project, tenant=tenant),
        ):
            raise BackendError("RESOURCE_NOT_FOUND", "Maintenance project unavailable")
        rows = (
            conn.execute(
                text("""SELECT a.id,a.storage_key,a.store_id FROM fea.artifacts a
            WHERE a.tenant_id=:tenant AND a.project_id=:project
            AND a.kind IN ('diagnostic','result_field','result_manifest','result_export')
            AND a.state IN ('uploading','staged','failed','corrupt','deleting')
            AND (a.state <> 'uploading' OR EXISTS(SELECT 1 FROM fea.analysis_jobs stopped
                WHERE stopped.id=a.job_id AND stopped.state IN ('succeeded','failed','cancelled')))
            AND a.created_at < clock_timestamp()-make_interval(hours=>:hours)
            AND NOT EXISTS(SELECT 1 FROM fea.result_sets r
                WHERE a.id IN (r.manifest_id,r.fields_id,r.raw_id))
            AND NOT EXISTS(SELECT 1 FROM fea.analysis_jobs output
                WHERE output.task_output->'artifact'->>'artifact_id'=a.id::text)
            AND NOT EXISTS(SELECT 1 FROM fea.analysis_jobs j WHERE j.id=a.job_id
                AND (j.state NOT IN ('succeeded','failed','cancelled')
                     OR j.active_attempt_id=a.attempt_id))
            ORDER BY a.created_at,a.id LIMIT :limit"""),
                dict(tenant=tenant, project=project, hours=older_hours, limit=limit),
            )
            .mappings()
            .all()
        )
        if any(row["store_id"] != store.store_id for row in rows):
            raise BackendError("GC_STORE_MISMATCH", "GC requires the original private namespace")
        if apply:
            for row in rows:
                # These keys were selected under SHARE table locks, checked scoped FKs,
                # no live owner and no result reference. No recursive filesystem operation.
                conn.execute(
                    text("UPDATE fea.artifacts SET state='deleting' WHERE id=:id"),
                    dict(id=row["id"]),
                )
                store.delete(row["storage_key"])
                conn.execute(
                    text("UPDATE fea.artifacts SET state='deleted' WHERE id=:id"),
                    dict(id=row["id"]),
                )
        audit(
            conn,
            "gc_apply" if apply else "gc_dry_run",
            dict(ids=[str(row["id"]) for row in rows], hours=older_hours),
            tenant,
            project,
        )
    return dict(
        status="collected" if apply else "dry_run",
        count=len(rows),
        artifact_ids=[str(row["id"]) for row in rows],
    )
