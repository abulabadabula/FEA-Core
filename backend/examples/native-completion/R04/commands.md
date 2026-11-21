# R04 recorded commands

Windows PowerShell, repository backend unless noted. Native policies always enabled. Numerical commands set `OPENBLAS_NUM_THREADS=1` and `OMP_NUM_THREADS=1`. No vendor extra, external FE executable, commit/push or deployment.

- `python scripts/export_contracts.py`; `python scripts/export_web_types.py`; `python scripts/export_web_types.py --check` through `.venv/Scripts/python.exe`.
- `python -m pytest -q tests/contracts/test_r04_plans.py --junitxml=examples/native-completion/R04/initial.xml --native-report=examples/native-completion/R04/initial-native.json`; second round uses `round2.xml` and `round2-native.json`. Initial round failed and is retained.
- Final selected regression through `.venv/Scripts/python.exe -m pytest -q` with these paths, `--junitxml=examples/native-completion/R04/regression.xml --native-report=examples/native-completion/R04/regression-native.json`:

```text
tests/contracts/test_r04_plans.py
tests/contracts/test_r03_sections.py
tests/contracts/test_importers.py
tests/contracts/test_domain.py
tests/contracts/solvers/test_registry_plans.py
tests/contracts/http/test_api_contracts.py
tests/numerical/plane2d/test_production.py
tests/numerical/plane2d/test_mixed_production.py
tests/numerical/shells/test_mitc4_pipeline.py
tests/numerical/shells/test_surface_pipeline.py
tests/numerical/shells/test_planar_pipeline.py
tests/numerical/native3d/test_native3d_pipeline.py
tests/numerical/native3d/test_spatial_connections.py
tests/numerical/native3d/test_effective_timoshenko.py
tests/numerical/equal/test_equal_execution.py
tests/numerical/test_diaphragm_execution.py
tests/numerical/test_body_execution.py
```

- HTTP rounds 1–3: `.venv/Scripts/python.exe scripts/run_postgres_tests.py --test-path tests/integration/db/test_r04_http.py --timeout 300`. Each round gets a fresh loopback-only cluster; see individual result/pytest/native receipts.
- Browser rounds 1–5: same runner, `--test-path tests/integration/db/test_r04_browser.py --run-browser --timeout 300`. `FEA_BROWSER_MODULE=C:/Users/CSEen/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright`; `FEA_BROWSER_EXECUTABLE=C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`. Existing 180-second browser subprocess, 30-second normal UI waits, 90-second result wait, process/job limits and tolerances retained.
- In frontend: `$env:VITE_FEA_PROFILE='local'; npm run build`; `npm run test:native`. Final log files are `build.log` and `frontend.log`; earlier logs retained separately.
- `.venv/Scripts/ruff.exe check src` plus all new/changed R04 test modules, `.venv/Scripts/ruff.exe format --check src tests`, `.venv/Scripts/mypy.exe src --platform win32`, same with `--platform linux`. Actual test file paths are hashed in acceptance; format count 409. Linux is static checking only.
- `.venv/Scripts/uv.exe build --wheel --offline --out-dir .tools/native-completion-r04`.
- `$env:UV_PROJECT_ENVIRONMENT='.venv-native'; .venv/Scripts/uv.exe sync --locked --offline --no-dev --no-editable --extra sdk --extra s3`; then `.venv/Scripts/uv.exe pip install --python .venv-native/Scripts/python.exe --offline --no-deps --force-reinstall .tools/native-completion-r04/fea_backend-0.1.0-py3-none-any.whl`.
- `.venv-native/Scripts/python.exe -I scripts/smoke_installed.py`: source/package equality, packaged migrations, actual native 2D/3D CLI and isolated child, storage/quality and no vendor imports.
- `git diff --check`: clean, with existing Windows line-ending notices.
- `.venv/Scripts/python.exe examples/native-completion/R04/record_evidence.py`: copy immutable test receipts and generate checksums/index; no solver execution or database deletion.

The first artifact log-redirection attempt preceded creation of R04's directory and ran no tests. The directory was created before recorded test rounds. Ordinary sandbox launch was unavailable in this Windows session; narrowly scoped workspace commands used the approved execution path.
