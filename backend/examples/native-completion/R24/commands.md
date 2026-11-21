# R24 commands and retained rounds

All commands ran on Windows/Python 3.12.10 from `backend`, unless stated otherwise. These are affected checks, not complete ordinary/PG root runs. PostgreSQL 17.11 databases were created/stopped by the disposable runner. Heavy runs were serial; source, dependency and resource limits were unchanged during each passing profile.

Set `FEA_NATIVE_EVIDENCE_STEP=R24` for every test/fixture run. For installed recovery, set `FEA_TEST_RUNTIME_PYTHON` to the absolute `.venv-native/Scripts/python.exe` path **before pytest collection**. The early GC-only profile used the development interpreter; its checks do not execute lifecycle CLI recovery.

```powershell
.venv/Scripts/python.exe scripts/export_contracts.py
.venv/Scripts/python.exe scripts/export_web_types.py
.venv/Scripts/python.exe scripts/export_contracts.py --check
.venv/Scripts/python.exe scripts/export_web_types.py --check
.venv/Scripts/mypy.exe src
.venv/Scripts/mypy.exe --platform linux src
.venv/Scripts/ruff.exe check src/fea_backend/infrastructure/backup src/fea_backend/infrastructure/db/artifacts.py src/fea_backend/runtime/lifecycle.py src/fea_backend/domain/lifecycle.py scripts/export_contracts.py tests/contracts/test_lifecycle.py tests/integration/db/test_r24* tests/integration/db/test_recovery.py tests/integration/db/test_proposal_recovery.py
.venv/Scripts/python.exe -m pytest tests/contracts/test_lifecycle.py tests/contracts/test_runtime.py -q --junitxml=examples/native-completion/R24/contracts-final.xml --native-report=examples/native-completion/R24/contracts-final-native.json
.venv/Scripts/uv.exe build --offline --wheel --out-dir .tools/native-completion-r24
.venv/Scripts/uv.exe pip install --offline --python .venv-native/Scripts/python.exe --no-deps --reinstall .tools/native-completion-r24/fea_backend-0.1.0-py3-none-any.whl
.venv-native/Scripts/python.exe -I examples/native-completion/R24/verify-installed.py
.venv/Scripts/python.exe examples/native-completion/R24/run-regression.py
```

The regression wrapper retains exact targets/command, native selection/outcome manifest, JUnit and a 600-second deadline. It generates genuine R24 binary/mesh/viewer fixtures used by frontend tests. From `frontend`, with `VITE_FEA_PROFILE=local` and empty `VITE_FEA_API_URL`:

```powershell
npm run check:native
```

Three successful PostgreSQL profiles, each with the unchanged 300-second deadline:

```powershell
.venv/Scripts/python.exe scripts/run_postgres_tests.py --timeout-seconds 300 --test-path tests/integration/db/test_r24_lifecycle.py --test-path tests/integration/db/test_lifecycle.py --test-path tests/integration/db/test_artifacts.py
.venv/Scripts/python.exe scripts/run_postgres_tests.py --timeout-seconds 300 --test-path tests/integration/db/test_r24_recovery.py --test-path tests/integration/db/test_recovery.py
.venv/Scripts/python.exe scripts/run_postgres_tests.py --timeout-seconds 300 --run-browser --test-path tests/integration/db/test_r24_lifecycle.py --test-path tests/integration/db/test_proposal_recovery.py --test-path tests/integration/db/test_r24_browser.py
```

The final browser uses existing Playwright at `C:/Users/CSEen/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright` through `FEA_BROWSER_MODULE`, and installed Edge at `C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe` through `FEA_BROWSER_EXECUTABLE`. The test-only loopback SPA serves the actual local production build over the isolated restored database. Browser subprocess limit remains 180 seconds; restore CLI limit 120 seconds for this existing recovery flow. No production installation or browser operator endpoint is implied.

```powershell
.venv/Scripts/python.exe examples/native-completion/R24/freeze.py
.venv/Scripts/python.exe examples/native-completion/R24/finalize.py
```

`freeze.py` ran before the final retention/legacy/browser profile. `finalize.py` checks source/install/locks/predecessor hashes, copies genuine PG reports, verifies each passing profile separately and writes the acceptance/artifact map. It never cleans failed data or runs a solver.

Retained failures: first GC trigger-aging setup error; corrected pre-fix GC dry-run selecting a real referenced corrupt export; first new recovery driver using an unsupported job download URL (three failures/three passes); actual stale exact-probe browser failure. Their full reports/logs/failed data remain, separate from green profiles. The original UI hook and failed screenshots are retained. The missing-hatchling nonisolated build and initial missing-fixture frontend failures also remain. Fixes did not remove assertions, relax bounds/tolerances, execute vendor engines or overwrite historical receipts.
