"""Repair JSON containment precedence in frozen P-Delta and axial admission guards."""

from alembic import op

revision = "0024_task_guard_precedence"
down_revision = "0023_direct_diagnostics"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # JSON extraction and containment share precedence in PostgreSQL. Without
    # parentheses the right-hand extraction can be applied to a boolean result.
    for name in ("guard_pdelta_task", "guard_axial_task"):
        op.execute(f"""DO $$ DECLARE original text; definition text; BEGIN
          SELECT pg_get_functiondef('fea.{name}()'::regprocedure) INTO original;
          definition := replace(original,
            'NEW.task_payload->''settings''->''case_ids'' <@ p.payload->''request''->''case_ids''',
            '(NEW.task_payload->''settings''->''case_ids'') <@ (p.payload->''request''->''case_ids'')');
          IF definition=original THEN RAISE EXCEPTION 'task containment guard shape differs'; END IF;
          EXECUTE definition;
        END $$""")


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: restoring ambiguous admission SQL is unsafe")
