$ErrorActionPreference='Stop'
$Python='.venv/Scripts/python.exe'
$Out='examples/native-completion/R09'
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:FEA_NATIVE_EVIDENCE_STEP='R09'
function PythonCheck([string]$Log,[string[]]$Arguments){
    & $Python @Arguments *> "$Out/$Log"
    if($LASTEXITCODE -ne 0){throw "R09 check failed: $Log ($LASTEXITCODE)"}
}
PythonCheck 'regression-final.log' @('-m','pytest','-q','tests/contracts','tests/security','tests/integration/artifacts',
    'tests/numerical/frame2d','tests/numerical/shells','tests/numerical/native3d/test_native3d_pipeline.py',
    'tests/numerical/postprocessing/test_native_shared_static.py','tests/numerical/postprocessing/test_native_combinations_quality.py',
    "--junitxml=$Out/regression-final.xml","--native-report=$Out/regression-final-native.json")
PythonCheck 'mesh-view-runner-final.log' @('scripts/run_postgres_tests.py','--no-periodic-traceback','--timeout-seconds','300',
    '--test-path','tests/integration/db/test_r09_mesh_view.py')
& .venv/Scripts/ruff.exe check src tests scripts *> "$Out/ruff-final.log"
if($LASTEXITCODE -ne 0){throw 'Ruff failed'}
& .venv/Scripts/ruff.exe format --check src tests scripts *> "$Out/format-final.log"
if($LASTEXITCODE -ne 0){throw 'Format check failed'}
PythonCheck 'mypy-final-win32.log' @('-m','mypy','src')
PythonCheck 'mypy-final-linux.log' @('-m','mypy','--platform','linux','src')
PythonCheck 'contracts-final.log' @('scripts/export_web_types.py','--check')
Push-Location ../frontend
npm run test:native *> ../backend/examples/native-completion/R09/frontend-final.log
if($LASTEXITCODE -ne 0){throw 'Frontend tests failed'}
Pop-Location
& .venv/Scripts/uv.exe build --wheel --offline --out-dir .tools/native-completion-r09 *> "$Out/wheel.log"
if($LASTEXITCODE -ne 0){throw 'Wheel build failed'}
$env:UV_PROJECT_ENVIRONMENT='.venv-native'
& .venv/Scripts/uv.exe sync --locked --offline --no-dev --no-editable --extra sdk --extra s3 *> "$Out/sync-installed.log"
if($LASTEXITCODE -ne 0){throw 'Installed environment sync failed'}
& .venv/Scripts/uv.exe pip install --python .venv-native/Scripts/python.exe --offline --no-deps --force-reinstall .tools/native-completion-r09/fea_backend-0.1.0-py3-none-any.whl *> "$Out/install-wheel.log"
if($LASTEXITCODE -ne 0){throw 'Wheel install failed'}
$Python='.venv-native/Scripts/python.exe'
PythonCheck 'installed-final.log' @('-I','scripts/smoke_installed.py')
