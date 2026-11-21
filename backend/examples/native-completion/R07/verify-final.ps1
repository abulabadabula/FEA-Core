$ErrorActionPreference = 'Stop'
if (!(Test-Path -LiteralPath './src/fea_backend/cli.py')) { throw 'Run from backend' }
$Python = '.venv/Scripts/python.exe'
$Out = 'examples/native-completion/R07'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:FEA_BROWSER_MODULE = 'C:/Users/CSEen/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'
$env:FEA_BROWSER_EXECUTABLE = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
function PythonCheck([string]$Log, [string[]]$Arguments) {
    & $Python @Arguments *> "$Out/$Log"
    if ($LASTEXITCODE -ne 0) { throw "R07 check failed: $Log (exit $LASTEXITCODE)" }
}
$Regression = @(
    '-m', 'pytest', '-q',
    'tests/contracts/test_r07_connected.py',
    'tests/contracts/test_r06_surfaces.py', 'tests/contracts/test_r06_load_units.py',
    'tests/contracts/test_r05_frames.py', 'tests/contracts/test_r05_test_selection.py',
    'tests/contracts/test_r03_sections.py', 'tests/contracts/test_r04_plans.py',
    'tests/contracts/test_importers.py', 'tests/contracts/test_workspace_profile.py',
    'tests/contracts/test_domain.py', 'tests/contracts/solvers/test_registry_plans.py',
    'tests/contracts/http/test_api_contracts.py', 'tests/numerical/plane2d',
    'tests/numerical/shells', 'tests/numerical/frame2d',
    'tests/numerical/native3d/test_native3d_mechanics.py',
    'tests/numerical/native3d/test_native3d_pipeline.py',
    'tests/numerical/native3d/test_effective_timoshenko.py',
    'tests/numerical/native3d/test_spatial_connections.py',
    'tests/numerical/native3d/test_building_static.py',
    'tests/numerical/postprocessing/test_native_shared_static.py',
    'tests/numerical/postprocessing/test_native_combinations_quality.py',
    "--junitxml=$Out/regression.xml", "--native-report=$Out/regression-native.json"
)
PythonCheck 'regression.log' $Regression
$PG = @('scripts/run_postgres_tests.py', '--no-periodic-traceback', '--timeout-seconds', '300')
$Positive = 'tests/integration/db/test_r07_production.py::test_r07_source_frozen_child_and_formal_connected_building_fields'
PythonCheck 'connections-a-runner3.log' ($PG + @('--test-path', "${Positive}[floor]", '--test-path', "${Positive}[eccentric]"))
PythonCheck 'connections-b-runner2.log' ($PG + @('--test-path', "${Positive}[body]", '--test-path', "${Positive}[modified]", '--test-path', "${Positive}[rigid-uniform]"))
PythonCheck 'building-runner3.log' ($PG + @('--test-path', "${Positive}[columns]", '--test-path', "${Positive}[building]"))
PythonCheck 'rejections-runner2.log' ($PG + @('--test-path', 'tests/integration/db/test_r07_production.py::test_r07_invalid_spatial_and_building_plans_are_located_without_job'))
$Browser = 'tests/integration/db/test_r07_connected_browser.py::test_r07_real_connected_building_ui_and_frozen_result'
PythonCheck 'browser-floor-runner4.log' ($PG + @('--run-browser', '--test-path', "${Browser}[floor]"))
PythonCheck 'browser-body-runner3.log' ($PG + @('--run-browser', '--test-path', "${Browser}[body]"))
PythonCheck 'browser-building-runner3.log' ($PG + @('--run-browser', '--test-path', "${Browser}[building]"))
& .venv/Scripts/uv.exe build --wheel --offline --out-dir .tools/native-completion-r07 *> "$Out/wheel.log"
if ($LASTEXITCODE -ne 0) { throw 'Wheel build failed' }
$env:UV_PROJECT_ENVIRONMENT = '.venv-native'
& .venv/Scripts/uv.exe sync --locked --offline --no-dev --no-editable --extra sdk --extra s3 *> "$Out/sync-installed.log"
if ($LASTEXITCODE -ne 0) { throw 'Installed environment sync failed' }
& .venv/Scripts/uv.exe pip install --python .venv-native/Scripts/python.exe --offline --no-deps --force-reinstall .tools/native-completion-r07/fea_backend-0.1.0-py3-none-any.whl *> "$Out/install-wheel.log"
if ($LASTEXITCODE -ne 0) { throw 'Wheel install failed' }
$Python = '.venv-native/Scripts/python.exe'
PythonCheck 'installed.log' @('-I', 'scripts/smoke_installed.py')
PythonCheck 'installed-connected.log' @('-I', 'scripts/smoke_r07_installed.py')
