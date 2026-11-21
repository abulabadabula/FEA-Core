# Final selected Windows/local S2/S3 qualification

Run from `backend`; the exact current wheel/runtime preparation and byte audit are retained in `../advanced-gate-native-2026-11-16`. The test runtime is `.tools/r30-advanced-2026-11-16/runtime`; main `.venv-native` is never changed.

```powershell
$env:PYTHONPATH='src'
.venv/Scripts/python.exe -u examples/native-completion/R30/final-refresh-2026-11-16/run_groups.py
```

The command refreshes each module in its own disposable database, stops on failure, copies actual JUnit/native/runner receipts and binds only successful groups. Completed current groups are reused; the milestone checker independently revalidates all frozen inputs/evidence. Installed groups use the new interpreter with `-I`. Browser groups use existing bundled Playwright and installed Edge. No numerical/HTTP mocks, vendor solver, user DB or main runtime are used. Each `refresh-*/command.json` preserves exact target paths and harness limits; per-job limits remain unchanged. Failed combined-store and initial hinge-wall groups remain separate.

The clean ordinary run is one actual complete invocation, with an existing900s whole-suite envelope and one root mathematical thread; PG/browser are separate:

```powershell
$env:FEA_NATIVE_EVIDENCE_STEP='R30'
$env:FEA_NATIVE_EVIDENCE_RUN='current-native-2026-11-16-b'
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:MKL_NUM_THREADS='1'
.venv/Scripts/python.exe -m pytest --native-only --native-report=examples/native-completion/R30/current-native-2026-11-16-b/native-profile.json --junitxml=examples/native-completion/R30/current-native-2026-11-16-b/junit.xml -q
```

This run also generates the fixtures required by frontend tests. Preserve the same evidence environment when running frontend tests; explicitly choose the acceptance build's local profile and same-origin API. Actual execution used Node's npm entry point to avoid Windows shell quoting problems:

```powershell
$env:VITE_FEA_PROFILE='local'
$env:VITE_FEA_API_URL=''
Push-Location ../frontend
& 'C:/Program Files/nodejs/node.exe' 'C:/Program Files/nodejs/node_modules/npm/bin/npm-cli.js' run check:native
Pop-Location
```

The retained final frontend log contains225 passing tests and the explicit local build. An earlier default-profile build passed but changed chunk hashes; the subsequent local build reproduced every browser-tested asset byte. No UI replay is hidden behind a different bundle.

```powershell
.venv/Scripts/python.exe -m scripts.check_milestone --evidence examples/native-completion/R30/S2-Windows-local-2026-11-16 --output examples/native-completion/R30/S2-Windows-local-2026-11-16/milestone.json
.venv/Scripts/python.exe -m scripts.check_milestone --evidence examples/native-completion/R30/S3-Windows-local-2026-11-16 --output examples/native-completion/R30/S3-Windows-local-2026-11-16/milestone.json
```

Both actual commands return0/READY_FOR_REVIEW. Both actual `--require-g1` invocations return2 with full G1/deployment closed. One2814-case ordinary run and each passing PG profile are reused across gates; no failed profiles are merged. Selected scopes have85 distinct real-PG cases in21 passing profiles, including12 browser workflows, plus225 frontend checks/build. Delivery checksums are in `delivery/delivery.json`; the ZIP members and wheel bytes were checked against actual reviewed files. No private configuration, credential or database is packaged. Use fresh evidence suffixes for future reruns and retain historical receipts.
