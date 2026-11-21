# R06 recorded commands

Windows PowerShell; working directory `backend` unless stated. All numerical commands set `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`; native-only gate remains enabled. No vendor extras/solve/comparison or external FE executables, no commit/push/deployment, no personal cloud configuration changes.

Final selected regression: `.venv/Scripts/python.exe -m pytest -q` with these paths and `--junitxml=examples/native-completion/R06/regression.xml --native-report=examples/native-completion/R06/regression-native.json`:

```text
tests/contracts/test_r06_surfaces.py
tests/contracts/test_r06_load_units.py
tests/contracts/test_r05_frames.py
tests/contracts/test_r05_test_selection.py
tests/contracts/test_r03_sections.py
tests/contracts/test_r04_plans.py
tests/contracts/test_importers.py
tests/contracts/test_workspace_profile.py
tests/contracts/test_domain.py
tests/contracts/solvers/test_registry_plans.py
tests/contracts/http/test_api_contracts.py
tests/numerical/plane2d
tests/numerical/shells
tests/numerical/frame2d
tests/numerical/native3d/test_native3d_mechanics.py
tests/numerical/native3d/test_native3d_pipeline.py
tests/numerical/native3d/test_effective_timoshenko.py
tests/numerical/postprocessing/test_native_shared_static.py
tests/numerical/postprocessing/test_native_combinations_quality.py
```

- Initial and round2 use `tests/contracts/test_r06_surfaces.py` with `initial.*` / `round2.*`; 16 failed/5 passed configuration error retained, then21 passed. `tests/contracts/test_r06_load_units.py` produced `units.*` (10 passed). Both are included in the final1048 selection, not counted twice.
- `.venv/Scripts/python.exe -m tests.r06_cases` writes synthetic source/independent expected data; imports only JSON/Path, no FE calls.
- Real PG groups use `.venv/Scripts/python.exe scripts/run_postgres_tests.py --timeout 300` and repeated `--test-path` arguments. Exact positive nodes are `tests/integration/db/test_r06_surface_production.py::test_r06_frozen_surface_child_fields_masks_and_atomic_publication[KIND]`, grouped as `[plane-stress]`+`[plane-strain]`, `[membrane]`+`[plate-thin]`, `[shell-thin]`+`[shell-thick]`+`[mixed]`. Each group gets its own loopback-only cluster/process; `plane-runner1.log`, `surface-a-runner1.log`, `surface-b-runner1.log`.
- Eight refusal cases use `--test-path tests/integration/db/test_r06_surface_production.py::test_r06_unverified_surface_request_never_publishes_success`, `rejections-runner1.log`. Original stopped-successful cleanup guard retained; failed clusters are retained.
- Browser uses the same runner with `--run-browser --timeout 300 --test-path 'tests/integration/db/test_r06_surfaces_browser.py::test_r06_real_surface_ui_loads_sampling_refresh_and_frozen_result[KIND]'`. Each kind runs in a separate fresh process/cluster. Logs and failed media remain distinct by round, no combined-session passing claim.
- After plane-stress rounds1/3/4 crashed near timed all-thread dumps, round5 and the other six kinds explicitly add `--no-periodic-traceback` as a diagnostic control. It only sets pytest's optional `faulthandler_timeout=0`; the fatal handler remains enabled. Runner deadline300s/browser180s/UI30s/result90s/Worker CLI45s and physical checks are unchanged; `result.json` records periodic interval and enforced deadline. Runner default remains30s, and `runner-before-diagnostic-control.py` preserves original bytes. This profile does not certify R02 reliability or infer that all earlier crashes share a cause; see [upstream diagnostic issue](https://github.com/pytest-dev/pytest/issues/7022).
- Browser environment: `FEA_BROWSER_MODULE=C:/Users/CSEen/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright`; `FEA_BROWSER_EXECUTABLE=C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`. Original browser subprocess180s, normal UI30s, result90s and runner300s limits retained.
- After two access-violation rounds, the browser harness invokes existing `.venv/Scripts/python.exe -I -m fea_backend.workers --once` in a distinct process, using the same real application/queue DBs, private artifact directory, queue policy and exact native allowlist. Worker CLI timeout45s is the existing entry-point acceptance limit; no relaxed physical/resource/UI thresholds. Receipt verifies actual CLI exit/status/job ID in addition to formal API/SDK/UI results. No API response substitution.
- Frontend: `npm run test:native`, `$env:VITE_FEA_PROFILE='local'; npm run build`. Final `frontend.log` (89 passed) and `build.log`; earlier build logs retained (initial, before tree fix and before shared third-axis label correction).
- `.venv/Scripts/ruff.exe check src` and affected tests/scripts; `.venv/Scripts/ruff.exe format --check src tests scripts/run_postgres_tests.py`; `.venv/Scripts/mypy.exe src --platform win32` / `--platform linux` (268 sources). Linux is static checking only.
- `.venv/Scripts/python.exe scripts/export_contracts.py`; `scripts/export_web_types.py`; `scripts/export_web_types.py --check`. Actual public JSON/254 TS contract definitions unchanged.
- `.venv/Scripts/uv.exe build --wheel --offline --out-dir .tools/native-completion-r06`.
- `$env:UV_PROJECT_ENVIRONMENT='.venv-native'; .venv/Scripts/uv.exe sync --locked --offline --no-dev --no-editable --extra sdk --extra s3`; `.venv/Scripts/uv.exe pip install --python .venv-native/Scripts/python.exe --offline --no-deps --force-reinstall .tools/native-completion-r06/fea_backend-0.1.0-py3-none-any.whl`.
- `.venv-native/Scripts/python.exe -I scripts/smoke_installed.py`: source byte equality, packaged migrations, actual native2D/3D CLI/Windows isolated child, storage/quality, no vendor imports.
- `.venv-native/Scripts/python.exe -I scripts/smoke_r06_installed.py`: installed source importer→actual installed plane-stress/pressure Shell-Thick/shared-node EB+Shell-Thin CLI; independent tip/quality/DOF mask and 4/8/18 stress sampling checks. First run's end check compared a tuple to a list; original script/log retained. Corrected real empty-sequence guard, then this surface smoke alone reran successfully; generic smoke was already passed. Canonical inputs/requests and final measurements are under `installed-inputs/` and `installed-surfaces.json`.
- `ruff check` / `ruff format --check examples/native-completion/R06/record_evidence.py`; execute that script to copy existing R06 receipts and build SHA/index only. It asserts all declared runtime evidence exists before writing READY_FOR_REVIEW; no solver execution or DB deletion.
- Final `git diff --check` and SHA-256 audit. Preexisting unrelated dirty work preserved. Ordinary sandbox initialization was unavailable in this Windows session; narrowly scoped workspace commands used the approved execution path.

Failed and incomplete rounds remain failed/incomplete. Source hashes in native profiles cover application Python sources before/after each run; final driver and frontend/build hashes are recorded separately, with earlier driver corrections described in the implementation note. Linux runtime/full roots/engineering scale/cloud are not certified by this step.
