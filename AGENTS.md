# FEA-Core resource policy

- Never enable, create, restore, dispatch or rerun GitHub Actions. The owner has disabled Actions because the free quota is nearly exhausted.
- Run all automated tests locally. Never run acceptance, benchmarks, fault injection, synthetic jobs or health probes against hosted servers. Ask the owner to perform any necessary hosted manual test.
- Keep Git-triggered Vercel deployments disabled. Do not deploy or promote changes unless the owner explicitly requests a manual deployment.
- The owner expanded bounded online computation on 2026-11-24 to supported 3D frames, plates/shells and rigid floor connections. Only native-static-free-v2 (and native2d-free-v1 for rollback) may use the existing private Queue subscriber and short-lived Sandbox with durable database admission. Limit source/meshed nodes to 1000, spatial DOFs to 6000, one static load case, 30s/512 MiB/1 MiB results, and keep the shared monthly reservations unchanged. Keep FEA Cron disabled. Reuse the approved dependency snapshot with the exact reviewed runtime wheel; do not build another snapshot when its build/storage budget is exhausted. No hosted synthetic/acceptance computations. Environment flags alone must not bypass resource reservations.
- Use GitHub Free, Vercel Hobby and Supabase Free only. Do not upgrade plans, add paid services, or disable cost caps.
- Preserve existing data and login configuration. Hosted administration needed to disable resource use is permitted; it is not permission to run hosted tests.
- Local regression tests are retained and must not read production credentials or production database URLs.

- Before EVERY push, deployment/promotion, hosted environment update or database/configuration change, read [the mandatory operating rules](docs/FREE-TIER-OPERATIONS.zh-CN.md) and run scripts/free_tier_preflight.py for that operation. Do not bypass the hook or treat a push as deployment authorization.

- Native cloud engine qualification must be generated locally and loaded from the fixed package receipt. Never execute built-in benchmark/verification suites at hosted startup or inside a cloud attempt. The current online-computation request authorizes its necessary reviewed manual release; it does not authorize automatic deployments or future unrelated releases.
