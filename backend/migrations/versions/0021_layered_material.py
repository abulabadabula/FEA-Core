"""Admit explicit J2 MITC4 layer paths through the existing material-static queue."""

from alembic import op

revision = "0021_layered_material"
down_revision = "0020_material_static"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE OR REPLACE FUNCTION fea.guard_material_static_task() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NEW.kind='material_static' AND TG_OP='INSERT' AND NOT EXISTS(
        SELECT 1 FROM fea.analysis_plans p WHERE p.id=NEW.plan_id
        AND ROW(p.tenant_id,p.project_id,p.revision_id,p.plan_hash)
          IS NOT DISTINCT FROM ROW(NEW.tenant_id,NEW.project_id,NEW.revision_id,NEW.plan_hash)
        AND p.payload->'request'->>'kind'='linear_static'
        AND p.payload->'solver'->>'engine' LIKE 'native-%'
        AND p.payload->'execution'->'settings'->'compiler'->>'constraint_policy'='spatial_rigid_3d'
        AND coalesce(p.payload->'execution'->'mesh','null'::jsonb)='null'::jsonb
        AND ((NEW.task_payload->'definition'->>'material_policy'='fixed_geometry_bilinear_hinges'
          AND coalesce(NEW.task_payload->'definition'->'settings'->'constitutive'->'shells','[]'::jsonb)='[]'::jsonb)
          OR (NEW.task_payload->'definition'->>'material_policy'='fixed_geometry_j2_mitc4_layers'
          AND NEW.task_payload->'definition'->>'mass_policy'='not_used_in_static_material_path'
          AND NEW.task_payload->'definition'->>'transverse_shear'='elastic_layer_integrated_5_over_6'
          AND coalesce(NEW.task_payload->'definition'->'settings'->'constitutive'->'hinges','[]'::jsonb)='[]'::jsonb
          AND jsonb_array_length(NEW.task_payload->'definition'->'settings'->'constitutive'->'shells')>0))
        AND NEW.task_payload->>'source_plan_id'=p.id::text
        AND NEW.task_payload->>'source_plan_hash'=p.plan_hash
        AND NEW.task_payload->>'revision_id'=p.revision_id::text
        AND NEW.task_payload->>'compiled_hash'=p.payload->'execution'->>'compiled_hash'
        AND p.payload->'request'->'case_ids' ? (NEW.task_payload->'definition'->'settings'->>'case_id')
        AND (NEW.task_payload->'definition'->'settings'->>'preload_case_id' IS NULL
          OR p.payload->'request'->'case_ids' ? (NEW.task_payload->'definition'->'settings'->>'preload_case_id'))
        AND NEW.wall_ms=ceil((NEW.task_payload->>'wall_time_seconds')::numeric*1000)
        AND NEW.wall_ms BETWEEN 1 AND 120000
        AND NEW.memory_mib=(NEW.task_payload->>'memory_mib')::int
        AND NEW.memory_mib BETWEEN 32 AND 2048 AND NEW.max_attempts=1)
      THEN RAISE EXCEPTION 'invalid material-static input plan' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$""")


def downgrade() -> None:
    raise RuntimeError("FORWARD_REPAIR_REQUIRED: layered material tasks are durable history")
