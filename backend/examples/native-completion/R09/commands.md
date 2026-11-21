# R09 verification commands

Run the saved `verify-final.ps1` from `backend/`. It contains the exact affected
native regression selection, real refined-mesh test, Ruff/format/mypy/contracts,
fresh frontend fixture checks, offline wheel installation and installed smoke.
It stops at the first failed stage. These are separate profiles, not a root-suite
or long-session reliability claim.

Set `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1` and
`FEA_NATIVE_EVIDENCE_STEP=R09`. The last variable routes replayed R07/R08 fixture
writes under R09 and makes the frontend tests read the matching fresh fixtures;
historical evidence is checked separately and remains unchanged.

Build the browser application from `frontend/`:

```powershell
$env:FEA_NATIVE_EVIDENCE_STEP='R09'
npm run test:native
$env:VITE_FEA_PROFILE='local'
$env:VITE_FEA_API_URL=''
npm run build
```

Final real-browser profiles, from `backend/` after the build:

```powershell
$env:FEA_BROWSER_MODULE='C:/Users/CSEen/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'
$env:FEA_BROWSER_EXECUTABLE='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
$env:FEA_R09_BROWSER_ROUND='5'
foreach ($Case in @('beam2d','building','plane-stress')) {
  .venv/Scripts/python.exe scripts/run_postgres_tests.py --no-periodic-traceback --timeout-seconds 300 --run-browser --test-path "tests/integration/db/test_r09_browser.py::test_r09_real_static_viewer_probes_cancel_history_and_revocation[$Case]"
  if ($LASTEXITCODE -ne 0) { throw "Browser case failed: $Case" }
}
```

Heavy numerical, PostgreSQL, browser and installed smoke runs are serial. Browser
tests create two real native Worker CLI jobs, serve the actual built app over TCP,
read SDK float64 results, delay a genuine authorized response for race testing,
then test real result tombstones and database credential revocation. No FE result
or API response bytes are fabricated.

The explicit diagnostic profile omits periodic all-thread dumps only. Fatal
handling, PG300s/browser180s/UI30s/result90s/Worker CLI45s limits remain unchanged.
All failed or superseded rounds remain separate from final successes. Disposable
database cleanup is performed only by the existing checked runner after a stopped,
successful run; failed database evidence is retained.

`record-final.py` assembles the acceptance manifest after final profiles pass.
Run it without redirecting into a file it hashes, then run `record-final.py --check`.
The optional `hash-audit.log` is excluded from the hashed input tree.
