$ErrorActionPreference='Stop'
$Out='examples/native-completion/R10'
$Python='.venv/Scripts/python.exe'
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:PYTHONIOENCODING='utf-8'
$env:FEA_NATIVE_EVIDENCE_STEP='R10'
function PythonCheck([string]$Log,[string[]]$Arguments){
    & $Python @Arguments *> "$Out/$Log"
    if($LASTEXITCODE -ne 0){throw "R10 check failed: $Log"}
}
& .venv/Scripts/ruff.exe check src tests scripts *> "$Out/ruff-final.log"
if($LASTEXITCODE -ne 0){throw 'Ruff failed'}
& .venv/Scripts/ruff.exe format --check src tests scripts *> "$Out/format-final.log"
if($LASTEXITCODE -ne 0){throw 'Format check failed'}
PythonCheck 'mypy-final-win32.log' @('-m','mypy','--platform','win32','src')
PythonCheck 'mypy-final-linux.log' @('-m','mypy','--platform','linux','src')
PythonCheck 'contracts-final.log' @('scripts/export_web_types.py','--check')
& .venv/Scripts/uv.exe build --wheel --offline --out-dir .tools/native-completion-r10 *> "$Out/wheel.log"
if($LASTEXITCODE -ne 0){throw 'Wheel build failed'}
$env:UV_PROJECT_ENVIRONMENT='.venv-native'
& .venv/Scripts/uv.exe sync --locked --offline --no-dev --no-editable --extra sdk --extra s3 *> "$Out/sync-installed.log"
if($LASTEXITCODE -ne 0){throw 'Installed environment sync failed'}
& .venv/Scripts/uv.exe pip install --python .venv-native/Scripts/python.exe --offline --no-deps --force-reinstall .tools/native-completion-r10/fea_backend-0.1.0-py3-none-any.whl *> "$Out/install-wheel.log"
if($LASTEXITCODE -ne 0){throw 'Wheel installation failed'}
$Python='.venv-native/Scripts/python.exe'
PythonCheck 'installed-generic.log' @('-I','scripts/smoke_installed.py')
PythonCheck 'installed-r10-second.log' @('-I','scripts/smoke_r10_installed.py')
Write-Output 'Static and installed checks passed'
