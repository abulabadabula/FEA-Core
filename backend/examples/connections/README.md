# Source connection and adapter boundary evidence

Synthetic SI inputs, source reports, frozen request inputs and actual normalized
CLI bundles for seven independent hand-reference models. See
[mathematical references](../../implementation-notes/M22-connections.md),
[contract](../../docs/connections.md), [replay](replay.json) and
[acceptance receipt](acceptance.json).

`pynite-source-inventory.json` identifies the locally installed pinned vendor
source and selected public signatures. It does not certify shell or MPC behavior.
Released mechanism, unsupported shell and three spatial MPC rejection examples
remain separate from successful bundles. Source inspection itself never solves.

Reproduce from the existing full non-editable runtime, after syncing the locked
project into that runtime:

```powershell
.venv-m20-installed\Scripts\python.exe scripts/replay_connections.py
```

The script asserts an installed-package import and invokes the installed CLI with
`-I`. It does not import test fixtures or publish Worker results. API observations
and JUnit evidence are archived separately by `scripts/finalize_connections.py`
after a successful combined PostgreSQL run, using `--postgres-run` and the actual
pytest temporary capture directory. Acceptance requires a successful finishing
run. When `--partial-postgres-run` is supplied, the archiver preserves that run's
timeout receipt/log and verifies disjoint completed case IDs against the successful
remainder. An incomplete run alone cannot produce an acceptance receipt.

Current validation: 1475 ordinary tests passed. The 196-case PostgreSQL selection
completed across 151 logged passes before the 1800-second runner timeout and 45
successful remainder cases (JUnit 329.807 seconds). This is not one all-green
196-test run. The timed-out cluster stopped and its diagnostic data remains;
the successful remainder cluster stopped and its data was removed. Seventy
frontend and five client-example tests, local build, seven installed CLI reference
solves and five rejection boundaries passed. The formal backend's 210 sources
pass Windows/Linux-target static checks; Linux execution was not tested.

All models are synthetic. This directory contains no credentials or customer
engineering data. Historical phase evidence elsewhere retains its original pins.
