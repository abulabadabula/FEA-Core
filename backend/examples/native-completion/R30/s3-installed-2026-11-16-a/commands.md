# Selected installed S3 lifecycle

From `backend` in PowerShell, reuse the isolated current wheel/runtime prepared by the preceding [modal-history increment](../s2s3-gap-audit-2026-11-16/commands.md). No project reinstall is necessary because application/lock/migration bytes are unchanged. `python -I` audits source, installed package and wheel before executing jobs or restore.

```powershell
.venv/Scripts/ruff.exe check scripts/qualify_s3_installed.py tests/integration/db/test_s3_installed_restore.py
$env:PYTHONPATH='src'
$env:FEA_TEST_RUNTIME_PYTHON=(Resolve-Path '.tools/s2s3-review-2026-11-16/runtime/Scripts/python.exe').Path
$env:FEA_S3_INSTALLED_ROOT=(Resolve-Path '.tools/s2s3-review-2026-11-16').Path
$env:FEA_NATIVE_EVIDENCE_STEP='R30'
$env:FEA_NATIVE_EVIDENCE_RUN='s3-installed-2026-11-16-a'
.venv/Scripts/python.exe scripts/run_postgres_tests.py --test-path tests/integration/db/test_s3_installed_restore.py --timeout-seconds 600 --no-periodic-traceback
```

Use a new evidence suffix for any replay. One sequential integration case exercises P-Delta, unilateral axial, hinge static, metal-layer static and pure-hinge direct history. Each profile has an installed successful job and a failed job with immutable diagnostics. The real archive restores exact original status/checksums/diagnostics and typed query payloads. Error replies preserve status/code/details while their HTTP trace IDs identify new requests. Rotated credentials reject old authority and permit fresh reviewed jobs. Fresh result envelopes bind their own job/artifact; stable task/receipt/dependency hashes and numerical payloads must match exactly.

Each numerical job retains its existing 60 s wall/512 MiB limits; the 600 s envelope covers the whole disposable database group, including setup, 15 real numerical executions, dump/restore and readbacks. No enlarged numerical budgets, tolerance changes, mock numerical workers, vendor solver or main runtime/user database are involved. This is focused lifecycle evidence, not a full native/PG/browser/release regression.
