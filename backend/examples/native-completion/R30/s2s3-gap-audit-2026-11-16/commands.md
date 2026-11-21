# Current-source modal-history installed lifecycle

Run from `backend` in PowerShell. These commands create a separate qualification environment and owned disposable databases; do not substitute an existing user database or main runtime. The exact executed helper/test inputs from the initial failed run are preserved in `executed-inputs`; `inputs.json` binds the corrected inputs. Dependency versions come from the unchanged lock; no registry-install claim is made.

```powershell
.venv/Scripts/uv.exe build --offline --wheel --out-dir .tools/s2s3-review-2026-11-16/wheels
.venv/Scripts/uv.exe venv --offline --python .venv/Scripts/python.exe .tools/s2s3-review-2026-11-16/runtime
.venv/Scripts/uv.exe export --offline --frozen --no-dev --extra sdk --no-emit-project --format requirements-txt --output-file .tools/s2s3-review-2026-11-16/requirements.txt
.venv/Scripts/python.exe scripts/seed_r16_dependencies.py .tools/s2s3-review-2026-11-16
.venv/Scripts/uv.exe pip install --offline --no-deps --python .tools/s2s3-review-2026-11-16/runtime/Scripts/python.exe .tools/s2s3-review-2026-11-16/wheels/fea_backend-0.1.0-py3-none-any.whl
$env:PYTHONPATH='src'
$env:FEA_TEST_RUNTIME_PYTHON=(Resolve-Path '.tools/s2s3-review-2026-11-16/runtime/Scripts/python.exe').Path
$env:FEA_HISTORY_INSTALLED_ROOT=(Resolve-Path '.tools/s2s3-review-2026-11-16').Path
$env:FEA_NATIVE_EVIDENCE_STEP='R30'
$env:FEA_NATIVE_EVIDENCE_RUN='history-installed-2026-11-16-c'
.venv/Scripts/python.exe scripts/run_postgres_tests.py --test-path tests/integration/db/test_history_installed_restore.py --timeout-seconds 600 --no-periodic-traceback
.venv/Scripts/ruff.exe check scripts/qualify_history_installed.py tests/integration/db/test_history_installed_restore.py
```

Use a new evidence-run suffix for any replay. Runs `a`, `b` and `c` are separate receipts; no merged JUnit is created. The single integration case launches the installed CLI for a modal job, a history job and restored-authority execution, performs real backup/restore and independently checks signed numerical slices. It is not a complete native/PG/browser/release run. Browser/frontend, Linux, cloud, huge-scale and S3 lifecycle checks were not run in this increment. Fresh execution context hashes include per-attempt remaining budgets, so fresh whole-artifact checksums can differ; original restored checksums and all rerun numerical tile checksums/values must remain exact.
