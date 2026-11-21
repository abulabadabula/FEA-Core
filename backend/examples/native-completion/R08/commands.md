# R08 reproducible commands

Run backend commands from `backend/`. Set `OPENBLAS_NUM_THREADS=1` and
`OMP_NUM_THREADS=1`. Heavy numerical, database, browser and installed runs are serial.
`verify-final.ps1` contains the precise final regression and PostgreSQL node IDs,
wheel/sync/install and installed smoke commands; it stops at the first failed stage.
The existing runner creates real PG17.11 databases and retains failed databases.
Only successfully stopped disposable data is removed by its checked cleanup path.

Frontend:

```powershell
$env:VITE_FEA_PROFILE='local'
$env:VITE_FEA_API_URL=''
npm run test:native
npm run build
```

Actual browser (from backend, after the frontend build):

```powershell
$env:FEA_BROWSER_MODULE='C:/Users/CSEen/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'
$env:FEA_BROWSER_EXECUTABLE='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
.venv/Scripts/python.exe scripts/run_postgres_tests.py --run-browser --no-periodic-traceback --timeout-seconds 300 --test-path tests/integration/db/test_r08_indexed_browser.py
```

Final browser log: `browser-runner5.log`. Earlier invocation/build/login/wait/page-size
failures are retained separately; they are not counted as passing current profiles.
The browser executes the actual native worker CLI and isolated numerical child,
real binary transport, module Worker, conditional authorization and float64 API/SDK.
No fake server result, route response or numerical worker is substituted.

Static checks:

```powershell
.venv/Scripts/ruff.exe check src tests scripts
.venv/Scripts/ruff.exe format --check src tests scripts
.venv/Scripts/mypy.exe src
.venv/Scripts/mypy.exe --platform linux src
.venv/Scripts/python.exe scripts/export_contracts.py
.venv/Scripts/python.exe scripts/export_web_types.py --check
```

Evidence assembly runs `record-final.py` only after all final stages have passed,
then `record-final.py --check` verifies every recorded SHA. Run its assembly without
redirecting to a file inside its own hashed input tree. The optional hash-audit log
is excluded from that tree. Final profiles copy selected tests/outcomes, JUnit,
sanitized logs and runtime/cleanup receipts with frozen application-source hashes.
