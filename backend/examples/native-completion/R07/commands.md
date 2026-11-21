# R07 recorded commands

Windows PowerShell, working directory `backend`. Numerical commands set `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`. Native-only remains enabled; historical vendor suites are excluded before import and never counted passed. No commit/push/deployment or personal cloud changes.

- `.venv/Scripts/python.exe -m tests.r07_cases` writes seven synthetic frontend source fixtures from existing input JSON only. No historical results or FE verification functions are used as expected values. The floor has a genuine eccentric edge force; Body/building beams use explicitly sourced synthetic Ay/Az and stiffness factors; rigid-uniform includes explicit gravity plus UDL over the complete physical line.
- `.venv/Scripts/python.exe -m pytest tests/contracts/test_r07_connected.py -q --junitxml=... --native-report=...` produced initial/round2/round3/round4 logs. Initial converter typo and round2 real missing-reference metadata check failure remain in place. Later passing subsets are not counted twice in final regression.
- Frontend: `npm run test:native`; `$env:VITE_FEA_PROFILE='local'; npm run build`. Final 93 tests and local build are in `frontend.log` / `build.log`; initial and round2 logs retained. Applied the existing React review skill and repository frontend AGENTS conventions.
- Each real PG group uses `.venv/Scripts/python.exe scripts/run_postgres_tests.py --timeout-seconds 300 --no-periodic-traceback` with repeated exact `--test-path` selectors. Positive node: `tests/integration/db/test_r07_production.py::test_r07_source_frozen_child_and_formal_connected_building_fields[KIND]`; groups are columns+building, floor+eccentric, body+modified+rigid-uniform. Rejections select `tests/integration/db/test_r07_production.py::test_r07_invalid_spatial_and_building_plans_are_located_without_job` (six parameters). Original stopped-successful UUID-cluster cleanup guard remains; failed clusters are retained.
- Each browser case uses a fresh process/cluster with the same runner flags plus `--run-browser --test-path 'tests/integration/db/test_r07_connected_browser.py::test_r07_real_connected_building_ui_and_frozen_result[KIND]'`, for floor, body, building. Browser module `C:/Users/CSEen/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright`, executable `C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`.
- Browser profiles preserve runner300s/browser180s/UI30s/result90s/Worker CLI45s. The explicit diagnostic flag only disables optional periodic all-thread traceback; fatal handler remains enabled and the runner default remains30s. Actual built UI, authenticated API, real PG and `python -I -m fea_backend.workers --once` with exact native-connected allowlist and Windows native child are used; no response replacement. R02 remains PARTIAL.
- Browser floor round1: ambiguous modal Close selector. Round2: Worker CLI timeout45s and result timeout90s while a heavy frontend build ran concurrently; no root-cause assertion. Serial fresh round3 passes unchanged limits. Body round1 solved and passed the independent force probe, then correctly refused global UY as a local member component; driver requests actual local samples. Each failure keeps its logs/receipt/screenshot; passing reruns are independent, not stitched sessions.
- The first building PG/browser profiles had a common UX=0.002m lateral baseline. The final building profiles additionally prescribe one explicit UZ=-0.00001m differential vertical settlement at node:1, verify that frozen plan parameter and the actual nodal displacement, and recheck all six cut-wrench components. Original pre-settlement receipts/media remain separately labeled; the final installed building CLI uses the same vertical settlement. No frontend application or numerical source changed for this test-scope correction.

Final affected native selection uses `.venv/Scripts/python.exe -m pytest -q` and `--junitxml=examples/native-completion/R07/regression.xml --native-report=examples/native-completion/R07/regression-native.json`:

```text
tests/contracts/test_r07_connected.py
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
tests/numerical/native3d/test_spatial_connections.py
tests/numerical/native3d/test_building_static.py
tests/numerical/postprocessing/test_native_shared_static.py
tests/numerical/postprocessing/test_native_combinations_quality.py
```

- Ruff check/format on application and affected tests/drivers; strict mypy `src --platform win32` and `src --platform linux` (Linux static only). `scripts/export_contracts.py`, `scripts/export_web_types.py`, `scripts/export_web_types.py --check`; actual public schemas and254 TS definitions must not drift.
- `.venv/Scripts/uv.exe build --wheel --offline --out-dir .tools/native-completion-r07`.
- `$env:UV_PROJECT_ENVIRONMENT='.venv-native'; .venv/Scripts/uv.exe sync --locked --offline --no-dev --no-editable --extra sdk --extra s3`; then `.venv/Scripts/uv.exe pip install --python .venv-native/Scripts/python.exe --offline --no-deps --force-reinstall .tools/native-completion-r07/fea_backend-0.1.0-py3-none-any.whl`. Capture all streams.
- `.venv-native/Scripts/python.exe -I scripts/smoke_installed.py` and `scripts/smoke_r07_installed.py`: source byte equality/packaged migrations/real CLI/isolated Windows child, then four installed frontend importer→connected CLI cases with independent floor twist, wall couple, complete-line gravity/UDL wrench and building cuts/settlement. No checkout test imports.
- First installed connected smoke passed floor/Body/rigid-uniform, then genuinely rejected the building request as `PLAN_MODEL_MISMATCH`: the CLI compiled original prescribed-displacement order instead of the normalized frozen compiler settings. Fixed only that CLI handoff; all integrity checks remain. The installed test intentionally keeps the unsorted list. `before-cli-fix.whl`, `cli-frozen-settings.diff`, initial installed log and pre-fix regression/browser evidence remain. `verify-final.ps1` reruns all declared runtime profiles serially, rebuilds/reinstalls the wheel and runs both smokes against the final source; first failure stops the script. Final native regression1151/194.46s is distinct from pre-fix1151/213.27s.
- `ruff check` / `ruff format --check examples/native-completion/R07/record_evidence.py`, execute it to copy existing receipts and audit SHA only. It refuses READY_FOR_REVIEW until all declared profiles/installed/browser evidence exists and matches the same268 application sources, locks and preserved five vendor adapters. It never executes solvers or deletes DB data, and never overwrites R06 evidence.
- Final `git diff --check` and SHA audit. Unrelated preexisting dirty work preserved. Approved narrow workspace execution is used because ordinary Windows sandbox initialization is unavailable.

All failed/incomplete rounds remain failed/incomplete. Full native/PostgreSQL roots, Linux runtime, remote CI, cloud, concurrency, long-duration and engineering scale are not certified; R08 is next and has not started.
