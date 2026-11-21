# GitHub Actions disabled

The owner disabled Actions at repository level. There are no workflow definitions in this directory. Do not recreate `workflows/backend.yml`, add scheduled CI, enable Actions, or use GitHub-hosted runners. All tests run locally; hosted manual tests require the owner.

Pushing code does not authorize enabling CI or starting a Vercel build. Both Vercel projects also disable Git deployments in their vercel.json files.

Before every push/deploy/hosted configuration change, follow [the mandatory free-tier operating rules](../docs/FREE-TIER-OPERATIONS.zh-CN.md) and run the offline preflight. Never enable Actions or replace it with remote tests.
