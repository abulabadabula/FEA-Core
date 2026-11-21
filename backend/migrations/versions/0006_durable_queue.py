"""Frozen durable queue schema; no runtime metadata imports or automatic role creation."""

import sqlalchemy as sa
from alembic import op

revision = "0006_durable_queue"
down_revision = "0005_private_artifacts"
branch_labels = None
depends_on = None

POLICIES = [
    "CREATE INDEX ix_attempts_lease ON fea.job_attempts(state,lease_expires_at,id)",
    """CREATE FUNCTION fea.queue_budget_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF (to_jsonb(NEW)-ARRAY['reserved_ms','spent_ms','active_count','open_count',
        'active_memory_mib','last_claimed_at']) IS DISTINCT FROM
        (to_jsonb(OLD)-ARRAY['reserved_ms','spent_ms','active_count','open_count',
        'active_memory_mib','last_claimed_at'])
      THEN RAISE EXCEPTION 'immutable queue budget identity/policy' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""",
    """CREATE FUNCTION fea.is_queue_worker() RETURNS boolean
    LANGUAGE sql STABLE SET search_path=pg_catalog,fea AS $$ SELECT EXISTS(SELECT 1 FROM pg_roles r
      WHERE r.rolname='fea_queue_worker' AND pg_has_role(current_user,r.oid,'MEMBER')) $$""",
    """CREATE FUNCTION fea.queue_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'immutable queue record' USING ERRCODE='23514'; END $$""",
    """CREATE FUNCTION fea.queue_job_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF ROW(NEW.id,NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_id,NEW.plan_hash,
        NEW.created_by,NEW.identity,NEW.key_hash,NEW.request_hash,NEW.resource_class,
        NEW.max_attempts,NEW.wall_ms,NEW.memory_mib,NEW.created_at)
        IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.project_id,OLD.revision_id,OLD.plan_id,
        OLD.plan_hash,OLD.created_by,OLD.identity,OLD.key_hash,OLD.request_hash,OLD.resource_class,
        OLD.max_attempts,OLD.wall_ms,OLD.memory_mib,OLD.created_at)
      THEN RAISE EXCEPTION 'immutable job execution' USING ERRCODE='23514'; END IF;
      IF NEW.event_sequence<OLD.event_sequence OR NEW.fencing_token<OLD.fencing_token
        OR NEW.attempt_count<OLD.attempt_count OR NEW.spent_ms<OLD.spent_ms
        OR NEW.reserved_ms>OLD.reserved_ms
      THEN RAISE EXCEPTION 'non-monotonic queue update' USING ERRCODE='23514'; END IF;
      IF OLD.state IN ('succeeded','failed','cancelled') OR NEW.state='succeeded'
      THEN RAISE EXCEPTION 'terminal job or result publication unavailable'
        USING ERRCODE='23514'; END IF;
      IF NOT fea.is_queue_worker() AND NOT (
        (OLD.state IN ('queued','retry_wait') AND NEW.state='cancelled') OR
        (OLD.state='running' AND NEW.state='cancel_requested'))
      THEN RAISE EXCEPTION 'worker role required' USING ERRCODE='42501'; END IF;
      IF NOT (OLD.state=NEW.state OR
        (OLD.state='queued' AND NEW.state IN ('running','cancelled','failed')) OR
        (OLD.state='retry_wait' AND NEW.state IN ('queued','cancelled','failed')) OR
        (OLD.state='running' AND NEW.state IN ('cancel_requested','retry_wait','failed')) OR
        (OLD.state='cancel_requested' AND NEW.state IN ('cancelled','failed')))
      THEN RAISE EXCEPTION 'invalid job transition' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""",
    """CREATE TRIGGER queue_job_guard BEFORE UPDATE ON fea.analysis_jobs
    FOR EACH ROW EXECUTE FUNCTION fea.queue_job_guard()""",
    """CREATE FUNCTION fea.queue_attempt_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF ROW(NEW.id,NEW.tenant_id,NEW.project_id,NEW.job_id,NEW.ordinal,NEW.fencing_token,
        NEW.worker_id,NEW.started_at,NEW.deadline_at) IS DISTINCT FROM
        ROW(OLD.id,OLD.tenant_id,OLD.project_id,OLD.job_id,OLD.ordinal,OLD.fencing_token,
        OLD.worker_id,OLD.started_at,OLD.deadline_at) OR OLD.state<>'running'
      THEN RAISE EXCEPTION 'immutable attempt identity' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""",
    """CREATE TRIGGER queue_attempt_guard BEFORE UPDATE ON fea.job_attempts
    FOR EACH ROW EXECUTE FUNCTION fea.queue_attempt_guard()""",
]

for table in (
    "analysis_plans",
    "analysis_jobs",
    "job_attempts",
    "job_events",
    "queue_budget_ledger",
    "tenant_queue_budgets",
    "project_queue_budgets",
):
    POLICIES.extend(
        (
            f"ALTER TABLE fea.{table} ENABLE ROW LEVEL SECURITY",
            f"ALTER TABLE fea.{table} FORCE ROW LEVEL SECURITY",
            f"CREATE POLICY queue_worker ON fea.{table} FOR ALL "
            "USING(fea.is_queue_worker()) WITH CHECK(fea.is_queue_worker())",
        )
    )
    if table == "tenant_queue_budgets":
        predicate = (
            "tenant_id=fea.context_tenant() AND "
            "(fea.can_project(tenant_id,fea.context_project(),'analysis:submit') OR "
            "fea.can_project(tenant_id,fea.context_project(),'analysis:cancel'))"
        )
    else:
        predicate = (
            "tenant_id=fea.context_tenant() AND project_id=fea.context_project() AND "
            "(fea.can_project(tenant_id,project_id,'analysis:submit') OR "
            "fea.can_project(tenant_id,project_id,'analysis:cancel'))"
        )
    POLICIES.append(
        f"CREATE POLICY scoped_queue_read ON fea.{table} FOR SELECT USING("
        + (
            predicate
            if "budgets" in table
            else "tenant_id=fea.context_tenant() AND project_id=fea.context_project() "
            "AND (fea.can_project(tenant_id,project_id,'model:read') "
            "OR fea.can_project(tenant_id,project_id,'results:read'))"
        )
        + ")"
    )
    if table not in {"job_attempts"}:
        insert_owner = ""
        if table in {"analysis_jobs", "analysis_plans"}:
            insert_owner = " AND created_by=fea.context_principal()"
        if table == "analysis_jobs":
            insert_owner += " AND identity->>'principal_id'=created_by::text"
        POLICIES.append(
            f"CREATE POLICY scoped_queue_insert ON fea.{table} FOR INSERT "
            f"WITH CHECK({predicate}{insert_owner})"
        )
    if table in {"tenant_queue_budgets", "project_queue_budgets"}:
        POLICIES.append(
            f"CREATE TRIGGER queue_budget_guard BEFORE UPDATE ON fea.{table} "
            "FOR EACH ROW EXECUTE FUNCTION fea.queue_budget_guard()"
        )
    if table in {"analysis_jobs", "tenant_queue_budgets", "project_queue_budgets"}:
        owner = (
            " AND (created_by=fea.context_principal() OR "
            "fea.can_project(tenant_id,project_id,'analysis:cancel:any'))"
            if table == "analysis_jobs"
            else ""
        )
        POLICIES.append(
            f"CREATE POLICY scoped_queue_update ON fea.{table} FOR UPDATE "
            f"USING({predicate}{owner}) WITH CHECK({predicate}{owner})"
        )
    if table in {"analysis_plans", "job_events", "queue_budget_ledger"}:
        POLICIES.append(
            f"CREATE TRIGGER immutable_{table} BEFORE UPDATE OR DELETE "
            f"ON fea.{table} FOR EACH ROW EXECUTE FUNCTION fea.queue_immutable()"
        )
    if table != "tenant_queue_budgets":
        linked = ""
        if table == "analysis_plans":
            linked = (
                " AND EXISTS(SELECT 1 FROM fea.models m WHERE "
                "m.id=analysis_plans.model_id AND m.tenant_id=analysis_plans.tenant_id "
                "AND m.project_id=analysis_plans.project_id AND m.deleted_at IS NULL)"
            )
        elif table == "analysis_jobs":
            linked = (
                " AND EXISTS(SELECT 1 FROM fea.analysis_plans p "
                "WHERE p.id=analysis_jobs.plan_id AND p.tenant_id=analysis_jobs.tenant_id "
                "AND p.project_id=analysis_jobs.project_id)"
            )
        elif table in {"job_events", "job_attempts", "queue_budget_ledger"}:
            linked = (
                f" AND EXISTS(SELECT 1 FROM fea.analysis_jobs j WHERE j.id={table}.job_id "
                f"AND j.tenant_id={table}.tenant_id AND j.project_id={table}.project_id)"
            )
        POLICIES.append(
            f"CREATE POLICY queue_parent_live ON fea.{table} AS RESTRICTIVE "
            "USING(fea.is_queue_worker() OR (EXISTS(SELECT 1 FROM fea.projects p "
            f"WHERE p.id={table}.project_id AND p.tenant_id={table}.tenant_id "
            f"AND p.deleted_at IS NULL){linked}))"
        )


def upgrade() -> None:
    for statement in (*TABLES, *POLICIES):
        op.execute(sa.text(statement))


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: use a verified backup or a repair migration")


TABLES = (
    """CREATE TABLE fea.tenant_queue_budgets (
    tenant_id UUID NOT NULL,
    budget_ms BIGINT NOT NULL,
    reserved_ms BIGINT DEFAULT '0' NOT NULL,
    spent_ms BIGINT DEFAULT '0' NOT NULL,
    active_count INTEGER DEFAULT '0' NOT NULL,
    open_count INTEGER DEFAULT '0' NOT NULL,
    active_memory_mib INTEGER DEFAULT '0' NOT NULL,
    concurrency_limit INTEGER NOT NULL,
    memory_limit_mib INTEGER NOT NULL,
    open_limit INTEGER NOT NULL,
    last_claimed_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_tenant_queue_budgets PRIMARY KEY (tenant_id),
    CONSTRAINT ck_tenant_queue_budgets_funds CHECK (budget_ms>0 AND reserved_ms>=0 AND
    spent_ms>=0 AND reserved_ms+spent_ms<=budget_ms),
    CONSTRAINT ck_tenant_queue_budgets_concurrency CHECK (concurrency_limit>0 AND
    active_count>=0 AND active_count<=concurrency_limit),
    CONSTRAINT ck_tenant_queue_budgets_open CHECK (open_limit>0 AND open_count>=0 AND
    open_count<=open_limit),
    CONSTRAINT ck_tenant_queue_budgets_memory CHECK (memory_limit_mib>0 AND active_memory_mib>=0
    AND active_memory_mib<=memory_limit_mib),
    CONSTRAINT fk_tenant_queue_budgets_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES
    fea.tenants (id)
    )""",
    """CREATE TABLE fea.project_queue_budgets (
    tenant_id UUID NOT NULL,
    project_id UUID NOT NULL,
    budget_ms BIGINT NOT NULL,
    reserved_ms BIGINT DEFAULT '0' NOT NULL,
    spent_ms BIGINT DEFAULT '0' NOT NULL,
    active_count INTEGER DEFAULT '0' NOT NULL,
    open_count INTEGER DEFAULT '0' NOT NULL,
    active_memory_mib INTEGER DEFAULT '0' NOT NULL,
    concurrency_limit INTEGER NOT NULL,
    memory_limit_mib INTEGER NOT NULL,
    open_limit INTEGER NOT NULL,
    last_claimed_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_project_queue_budgets PRIMARY KEY (tenant_id, project_id),
    CONSTRAINT ck_project_queue_budgets_funds CHECK (budget_ms>0 AND reserved_ms>=0 AND
    spent_ms>=0 AND reserved_ms+spent_ms<=budget_ms),
    CONSTRAINT ck_project_queue_budgets_concurrency CHECK (concurrency_limit>0 AND
    active_count>=0 AND active_count<=concurrency_limit),
    CONSTRAINT ck_project_queue_budgets_open CHECK (open_limit>0 AND open_count>=0 AND
    open_count<=open_limit),
    CONSTRAINT ck_project_queue_budgets_memory CHECK (memory_limit_mib>0 AND
    active_memory_mib>=0 AND active_memory_mib<=memory_limit_mib),
    CONSTRAINT fk_queue_budget_project FOREIGN KEY(tenant_id, project_id) REFERENCES
    fea.projects (tenant_id, id)
    )""",
    """CREATE TABLE fea.analysis_plans (
    id UUID NOT NULL,
    model_id UUID NOT NULL,
    revision_id UUID NOT NULL,
    created_by UUID NOT NULL,
    plan_hash VARCHAR(71) NOT NULL,
    payload JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    tenant_id UUID NOT NULL,
    project_id UUID NOT NULL,
    CONSTRAINT pk_analysis_plans PRIMARY KEY (id),
    CONSTRAINT uq_plan_revision UNIQUE (tenant_id, project_id, revision_id, id),
    CONSTRAINT fk_plan_revision FOREIGN KEY(tenant_id, project_id, model_id, revision_id)
    REFERENCES fea.model_revisions (tenant_id, project_id, model_id, id),
    CONSTRAINT fk_plan_creator FOREIGN KEY(tenant_id, created_by) REFERENCES fea.memberships
    (tenant_id, user_id),
    CONSTRAINT ck_analysis_plans_hash CHECK (plan_hash ~ '^sha256:[a-f0-9]{64}$'),
    CONSTRAINT ck_analysis_plans_payload CHECK (payload->>'plan_id'=id::text AND
    payload->>'plan_hash'=plan_hash AND payload->>'revision_id'=revision_id::text)
    )""",
    """CREATE TABLE fea.analysis_jobs (
    id UUID NOT NULL,
    revision_id UUID NOT NULL,
    plan_id UUID NOT NULL,
    plan_hash VARCHAR(71) NOT NULL,
    created_by UUID NOT NULL,
    identity JSONB NOT NULL,
    key_hash VARCHAR(71) NOT NULL,
    request_hash VARCHAR(71) NOT NULL,
    resource_class VARCHAR(20) NOT NULL,
    max_attempts INTEGER NOT NULL,
    wall_ms BIGINT NOT NULL,
    memory_mib INTEGER NOT NULL,
    state VARCHAR(20) DEFAULT 'queued' NOT NULL,
    phase VARCHAR(20),
    attempt_count INTEGER DEFAULT '0' NOT NULL,
    fencing_token BIGINT DEFAULT '0' NOT NULL,
    active_attempt_id UUID,
    event_sequence BIGINT DEFAULT '0' NOT NULL,
    reserved_ms BIGINT NOT NULL,
    spent_ms BIGINT DEFAULT '0' NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    available_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    finished_at TIMESTAMP WITH TIME ZONE,
    error_code VARCHAR(64),
    tenant_id UUID NOT NULL,
    project_id UUID NOT NULL,
    CONSTRAINT pk_analysis_jobs PRIMARY KEY (id),
    CONSTRAINT uq_jobs_scope UNIQUE (tenant_id, project_id, id),
    CONSTRAINT uq_jobs_revision UNIQUE (tenant_id, project_id, revision_id, id),
    CONSTRAINT uq_job_key UNIQUE (tenant_id, project_id, created_by, key_hash),
    CONSTRAINT fk_job_plan FOREIGN KEY(tenant_id, project_id, revision_id, plan_id) REFERENCES
    fea.analysis_plans (tenant_id, project_id, revision_id, id),
    CONSTRAINT fk_job_creator FOREIGN KEY(tenant_id, created_by) REFERENCES fea.memberships
    (tenant_id, user_id),
    CONSTRAINT ck_analysis_jobs_state CHECK (state IN
    ('queued','running','retry_wait','cancel_requested','cancelled','failed','succeeded')),
    CONSTRAINT ck_analysis_jobs_limits CHECK (resource_class IN ('interactive','batch') AND
    max_attempts BETWEEN 1 AND 3 AND attempt_count BETWEEN 0 AND max_attempts AND
    fencing_token=attempt_count AND wall_ms>0 AND memory_mib>0 AND reserved_ms>=0 AND
    spent_ms>=0 AND reserved_ms+spent_ms<=wall_ms*max_attempts),
    CONSTRAINT ck_analysis_jobs_lifecycle CHECK ((state IN
    ('running','cancel_requested'))=(active_attempt_id IS NOT NULL) AND (state IN
    ('succeeded','failed','cancelled'))=(finished_at IS NOT NULL))
    )""",
    """CREATE INDEX ix_jobs_ready ON fea.analysis_jobs (state, available_at, tenant_id, project_id,
    created_at)""",
    """CREATE TABLE fea.job_attempts (
    id UUID NOT NULL,
    job_id UUID NOT NULL,
    ordinal INTEGER NOT NULL,
    fencing_token BIGINT NOT NULL,
    worker_id UUID NOT NULL,
    state VARCHAR(20) NOT NULL,
    started_at TIMESTAMP WITH TIME ZONE NOT NULL,
    heartbeat_at TIMESTAMP WITH TIME ZONE NOT NULL,
    lease_expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    deadline_at TIMESTAMP WITH TIME ZONE NOT NULL,
    finished_at TIMESTAMP WITH TIME ZONE,
    charged_ms BIGINT DEFAULT '0' NOT NULL,
    error_code VARCHAR(64),
    tenant_id UUID NOT NULL,
    project_id UUID NOT NULL,
    CONSTRAINT pk_job_attempts PRIMARY KEY (id),
    CONSTRAINT uq_attempt_scope UNIQUE (tenant_id, project_id, job_id, id),
    CONSTRAINT uq_attempt_ordinal UNIQUE (job_id, ordinal),
    CONSTRAINT fk_attempt_job FOREIGN KEY(tenant_id, project_id, job_id) REFERENCES
    fea.analysis_jobs (tenant_id, project_id, id),
    CONSTRAINT ck_job_attempts_limits CHECK (ordinal>0 AND fencing_token=ordinal AND
    charged_ms>=0 AND lease_expires_at<=deadline_at AND started_at<deadline_at),
    CONSTRAINT ck_job_attempts_state CHECK (state IN
    ('running','failed','expired','cancelled','succeeded') AND (state='running')=(finished_at IS
    NULL))
    )""",
    """CREATE TABLE fea.job_events (
    job_id UUID NOT NULL,
    sequence BIGINT NOT NULL,
    attempt_id UUID,
    state VARCHAR(20) NOT NULL,
    phase VARCHAR(20),
    code VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    tenant_id UUID NOT NULL,
    project_id UUID NOT NULL,
    CONSTRAINT pk_job_events PRIMARY KEY (job_id, sequence),
    CONSTRAINT fk_event_job FOREIGN KEY(tenant_id, project_id, job_id) REFERENCES
    fea.analysis_jobs (tenant_id, project_id, id),
    CONSTRAINT fk_event_attempt FOREIGN KEY(tenant_id, project_id, job_id, attempt_id)
    REFERENCES fea.job_attempts (tenant_id, project_id, job_id, id),
    CONSTRAINT ck_job_events_sequence CHECK (sequence>0 AND code ~ '^[A-Z][A-Z0-9_]{0,63}$')
    )""",
    """CREATE TABLE fea.queue_budget_ledger (
    id UUID NOT NULL,
    job_id UUID NOT NULL,
    attempt_id UUID,
    code VARCHAR(20) NOT NULL,
    reserved_delta_ms BIGINT NOT NULL,
    spent_delta_ms BIGINT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    tenant_id UUID NOT NULL,
    project_id UUID NOT NULL,
    CONSTRAINT pk_queue_budget_ledger PRIMARY KEY (id),
    CONSTRAINT fk_ledger_job FOREIGN KEY(tenant_id, project_id, job_id) REFERENCES
    fea.analysis_jobs (tenant_id, project_id, id),
    CONSTRAINT fk_ledger_attempt FOREIGN KEY(tenant_id, project_id, job_id, attempt_id)
    REFERENCES fea.job_attempts (tenant_id, project_id, job_id, id),
    CONSTRAINT ck_queue_budget_ledger_entry CHECK (code IN ('RESERVE','CHARGE','REFUND') AND
    spent_delta_ms>=0)
    )""",
    """ALTER TABLE fea.artifacts ADD CONSTRAINT fk_artifact_attempt FOREIGN KEY(tenant_id,
    project_id, job_id, attempt_id) REFERENCES fea.job_attempts (tenant_id, project_id, job_id,
    id)""",
    """ALTER TABLE fea.artifacts ADD CONSTRAINT fk_artifact_job FOREIGN KEY(tenant_id, project_id,
    revision_id, job_id) REFERENCES fea.analysis_jobs (tenant_id, project_id, revision_id, id)""",
    """ALTER TABLE fea.analysis_jobs ADD CONSTRAINT fk_job_active_attempt FOREIGN KEY(tenant_id,
    project_id, id, active_attempt_id) REFERENCES fea.job_attempts (tenant_id, project_id,
    job_id, id)""",
    """ALTER TABLE fea.artifacts ADD CONSTRAINT ck_artifacts_job_context CHECK (job_id IS NULL OR
    (revision_id IS NOT NULL AND attempt_id IS NOT NULL))""",
)
