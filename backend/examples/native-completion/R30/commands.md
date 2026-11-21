# R30-S1 executed workflow

Windows/Python3.12.10, native-only. Commands run from `backend` unless noted. All test commands set `FEA_NATIVE_EVIDENCE_STEP=R30`; prior evidence remains historical. No commit/push/deployment, production/user database, new environment or external FE program is used.

```powershell
.venv/Scripts/python.exe examples/native-completion/R30/start.py
.venv/Scripts/python.exe -m pytest tests/reliability/test_milestone_gate.py -q --junitxml=examples/native-completion/R30/gate-tests-first.xml --native-report=examples/native-completion/R30/gate-tests-first-native.json
.venv-native/Scripts/python.exe -I examples/native-completion/R30/verify-installed.py
.venv/Scripts/python.exe -m pytest --collect-only -q --native-report=examples/native-completion/R30/collection-native.json
.venv/Scripts/python.exe examples/native-completion/R30/run-full-native.py ordinary-first
.venv/Scripts/python.exe examples/native-completion/R30/prepare.py
.venv/Scripts/python.exe examples/native-completion/R30/run-frontend.py
.venv/Scripts/python.exe scripts/export_contracts.py --check
.venv/Scripts/python.exe scripts/export_web_types.py --check
.venv/Scripts/mypy.exe src
.venv/Scripts/mypy.exe --platform linux src
.venv/Scripts/python.exe examples/native-completion/R30/freeze.py
.venv/Scripts/python.exe examples/native-completion/R30/run-profiles.py
.venv/Scripts/python.exe examples/native-completion/R30/package.py
.venv/Scripts/uv.exe export --offline --frozen --no-dev --extra sdk --format requirements-txt --no-emit-project --output-file .tools/native-completion-r30/requirements.txt
```

`run-full-native.py` retains the complete ordinary invocation, JUnit, exact native outcome/selection manifest, GIL-held diagnostic snapshots and1800-second suite deadline. Individual numerical/process/CLI bounds remain unchanged. The independent collection manifest must equal the completed selection; optional PG/browser suites are explicitly separate.

`run-frontend.py` executes actual `npm run check:native` from `frontend` through the Windows command interpreter, with `VITE_FEA_PROFILE=local` and empty public API URL. It retains the exact command,128-test counts, build result, duration and log checksum. It uses genuine current backend-generated binary/mesh/viewer fixtures.

The exact17 PG profile selections are in `profiles-config.json`; actual commands and every round are retained under `profiles/<label>/round-*`. `run-profiles.py` runs them **serially**. Each run uses `scripts/run_postgres_tests.py`; the declared combined53-case runtime/SDK/restore/browser session retains the original1800-second long-session envelope, while all smaller profiles use300 seconds. Real browser subprocesses remain180 seconds; numerical/Worker/restore bounds are unchanged. There is no synthesized combined green XML. Every successful owned cluster must stop and pass verified cleanup; failed data/logs/XML/native manifests remain.

Before collection, installed flows set `FEA_TEST_RUNTIME_PYTHON` and `FEA_R21_WORKER_PYTHON` to the absolute `.venv-native/Scripts/python.exe`. The unchanged R24 wheel is reused only after all283 source/13 migration bytes match. Browser runs use the existing Playwright module at `C:/Users/CSEen/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright` and installed Edge at `C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`. BLAS/OMP threads are one. All declared files and1922 predecessor evidence files are checked before/after each PG profile.

The initial relative/absolute predecessor-collector error is retained in `setup-first.json`; it occurred before full regression/install execution. It was corrected before the successful full run. Two now-unused imports were removed in DB-only receipt-routing helpers after ordinary collection; ordinary never imports that directory without its explicit opt-in. No application, frontend or numerical source changes. The incomplete milestone CLI was actually exercised and correctly returned2 without a report; see `incomplete-check-exit.json`.

After all17 integration profiles completed, the gate matcher was corrected without changing runtime/frontend code. `frozen-inputs-integration.json`, `collection-first-native.json`, `runs-integration.json` and the original checker/test bytes preserve the first tool revision. Only the checker and its unit test differ in the revised `frozen-inputs.json`. The16-case boundary run and new complete2225-case ordinary profile passed; the earlier2223-case full run remains separate. The current ordinary descriptor in `runs.json` names `ordinary-final`.

These additional commands were executed:

```powershell
.venv/Scripts/python.exe -m pytest tests/reliability/test_milestone_gate.py -q --junitxml=examples/native-completion/R30/gate-tests-final.xml --native-report=examples/native-completion/R30/gate-tests-final-native.json
.venv/Scripts/python.exe -m pytest --collect-only -q --native-report=examples/native-completion/R30/collection-native.json
.venv/Scripts/python.exe examples/native-completion/R30/run-full-native.py ordinary-final
```

The closing commands were then executed:

```powershell
.venv/Scripts/python.exe scripts/benchmark_runtime.py --samples 3 --concurrency 2 --output examples/native-completion/R30/benchmark.json
.venv/Scripts/python.exe -m scripts.check_milestone --evidence examples/native-completion/R30 --output examples/native-completion/R30/milestone.json
.venv/Scripts/python.exe -m scripts.check_milestone --evidence examples/native-completion/R30 --output examples/native-completion/R30/full-g1-blocked.json --require-g1
.venv/Scripts/python.exe examples/native-completion/R30/finalize.py
```

The full-G1 command must retain exit2 even when selected local readiness passes. Benchmark source/lock/script hashes bind six real native2D/3D samples, including independent errors and observed resources; no queue/engineering-scale SLA is inferred. The finalizer checks source/install/archive/dependency/doc/evidence hashes and writes a separate acceptance/artifact index. Current runtime/G1 status is authoritative only in the actual completed milestone/acceptance receipts, not this command plan.
