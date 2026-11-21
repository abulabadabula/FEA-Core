# R05 recorded commands

Windows PowerShell; working directory `backend` unless noted. Native-only policy remains enabled; numerical commands set `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`. Logs preserve each round independently. No vendor solve/comparison, external FE executable, commit/push/deployment or cloud configuration changes.

Final selected regression via `.venv/Scripts/python.exe -m pytest -q`, followed by these paths and `--junitxml=examples/native-completion/R05/regression.xml --native-report=examples/native-completion/R05/regression-native.json`:

```text
tests/contracts/test_r05_frames.py
tests/contracts/test_r05_test_selection.py
tests/contracts/test_r03_sections.py
tests/contracts/test_r04_plans.py
tests/contracts/test_importers.py
tests/contracts/test_workspace_profile.py
tests/contracts/test_domain.py
tests/contracts/solvers/test_registry_plans.py
tests/contracts/http/test_api_contracts.py
tests/numerical/frame2d
tests/numerical/native3d/test_native3d_mechanics.py
tests/numerical/native3d/test_native3d_pipeline.py
tests/numerical/native3d/test_effective_timoshenko.py
tests/numerical/postprocessing/test_native_shared_static.py
tests/numerical/postprocessing/test_native_combinations_quality.py
```

- Earlier physics rounds use `test_r05_frames.py`, `initial`/`round2`/`round3`/`round4` XML/native/log files. Selector safety tests also have `selection.*`. Earlier regression/wheel before publisher fix are under `before-publication-fix`; not substituted for final results.
- Real PostgreSQL: `.venv/Scripts/python.exe scripts/run_postgres_tests.py --test-path tests/integration/db/test_r05_frame_production.py --timeout 300` (three rounds).
- Failure rounds 1/2 use the same runner and `--test-path tests/integration/db/test_r05_frame_failures.py --timeout 300`. Final round adds `--test-path tests/integration/db/test_r05_publication_guards.py`, covering real existing lease/fence/COMMIT replay paths.
- Browser combined rounds 1–4 use `--test-path tests/integration/db/test_r05_frames_browser.py --run-browser --timeout 300`. Independent rounds 5/8 select the exact node `tests/integration/db/test_r05_frames_browser.py::test_r05_frame_ui_parameters_refresh_retry_history_and_cancel[2]`; rounds 6/7 select `[3]`. Each runner creates a fresh loopback cluster and process. Exact selected paths, run IDs, exit/timeout/cleanup outcomes appear in each `result.json`; failed or incomplete runs remain failed/incomplete.
- Browser environment: `FEA_BROWSER_MODULE=C:/Users/CSEen/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright`, `FEA_BROWSER_EXECUTABLE=C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`. Existing browser subprocess limit180s, normal UI wait30s and result wait90s retained. No widened physical tolerances or resource limits.
- `.venv/Scripts/python.exe -m tests.r05_cases` writes synthetic fixtures and independent formula expectations, without FE calls.
- Frontend: `$env:VITE_FEA_PROFILE='local'; npm run build`; `npm run test:native`. Final `build.log`/`frontend.log`; earlier build/initial logs remain separate.
- `.venv/Scripts/python.exe scripts/export_contracts.py`; `scripts/export_web_types.py`, then `scripts/export_web_types.py --check`. Actual JSON and 254 TS definitions unchanged.
- `.venv/Scripts/ruff.exe check src` plus affected R05 tests/scripts; `ruff format --check src tests` (417 files); `.venv/Scripts/mypy.exe src --platform win32` and `--platform linux` (268 sources). Linux checks are static only.
- `.venv/Scripts/uv.exe build --wheel --offline --out-dir .tools/native-completion-r05` after publisher fix.
- `$env:UV_PROJECT_ENVIRONMENT='.venv-native'; .venv/Scripts/uv.exe sync --locked --offline --no-dev --no-editable --extra sdk --extra s3`; `.venv/Scripts/uv.exe pip install --python .venv-native/Scripts/python.exe --offline --no-deps --force-reinstall .tools/native-completion-r05/fea_backend-0.1.0-py3-none-any.whl`.
- `.venv-native/Scripts/python.exe -I scripts/smoke_installed.py`:268 installed source bytes, packaged migrations, real native2D/3D CLI/Windows isolated child, storage/quality, vendor=[]; `installed.log`.
- `.venv/Scripts/ruff.exe check examples/native-completion/R05/record_evidence.py`; `ruff format` the same file; `.venv/Scripts/python.exe examples/native-completion/R05/record_evidence.py` copies only existing receipts and rebuilds SHA/index, without solvers or DB deletion. Checksum audit and `git diff --check` complete final archival checks.

Ordinary sandbox launch was unavailable in this Windows session; narrowly scoped workspace commands used the approved execution path. Failed databases are retained; only stopped successful UUID clusters were removed by the existing guarded runner. No failed and successful rounds are combined into a single passing run.
