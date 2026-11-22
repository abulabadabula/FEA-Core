-- Restore the previous admission thresholds without erasing usage or business data.
UPDATE fea.cloud_control SET daily_limit=3,account_daily_limit=2,monthly_limit=30 WHERE singleton;
-- Expanded CHECK bounds may remain; configured limits are authoritative.
