# FEA-Core resource policy

- Never enable, create, restore, dispatch or rerun GitHub Actions. The owner has disabled Actions because the free quota is nearly exhausted.
- Run all automated tests locally. Never run acceptance, benchmarks, fault injection, synthetic jobs or health probes against hosted servers. Ask the owner to perform any necessary hosted manual test.
- Keep Git-triggered Vercel deployments disabled. Do not deploy or promote changes unless the owner explicitly requests a manual deployment.
- Keep cloud computation, Vercel Queues and FEA Cron disabled. Do not create Sandbox instances or snapshots, or bypass the repository cost lock through an environment variable.
- Use GitHub Free, Vercel Hobby and Supabase Free only. Do not upgrade plans, add paid services, or disable cost caps.
- Preserve existing data and login configuration. Hosted administration needed to disable resource use is permitted; it is not permission to run hosted tests.
- Local regression tests are retained and must not read production credentials or production database URLs.

- Before EVERY push, deployment/promotion, hosted environment update or database/configuration change, read [the mandatory operating rules](docs/FREE-TIER-OPERATIONS.zh-CN.md) and run scripts/free_tier_preflight.py for that operation. Do not bypass the hook or treat a push as deployment authorization.
