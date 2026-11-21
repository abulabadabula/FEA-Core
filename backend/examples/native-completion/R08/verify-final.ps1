$ErrorActionPreference = 'Stop'
if (!(Test-Path -LiteralPath './src/fea_backend/application/result_queries/codec.py')) { throw 'Run from backend' }
$Python = '.venv/Scripts/python.exe'
$Out = 'examples/native-completion/R08'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
function PythonCheck([string]$Log, [string[]]$Arguments) {
    & $Python @Arguments *> "$Out/$Log"
    if ($LASTEXITCODE -ne 0) { throw "R08 check failed: $Log (exit $LASTEXITCODE)" }
}
$Regression = @('-m', 'pytest', '-q', 'tests/contracts', 'tests/security',
    'tests/integration/artifacts', 'tests/reliability/workers/test_numerical.py',
    'tests/numerical/shells', 'tests/numerical/frame2d',
    'tests/numerical/native3d/test_native3d_pipeline.py',
    'tests/numerical/test_body_execution.py', 'tests/numerical/test_diaphragm_execution.py',
    'tests/numerical/equal/test_equal_execution.py',
    'tests/numerical/postprocessing/test_native_shared_static.py',
    'tests/numerical/postprocessing/test_native_combinations_quality.py',
    "--junitxml=$Out/regression.xml", "--native-report=$Out/regression-native.json")
PythonCheck 'regression.log' $Regression
$PG = @('scripts/run_postgres_tests.py', '--no-periodic-traceback', '--timeout-seconds', '300')
$Positive = 'tests/integration/db/test_r08_results.py::test_r08_real_native_fields_equal_json_binary_chunks_and_immutable_versions'
PythonCheck 'production-final.log' ($PG + @('--test-path', $Positive))
PythonCheck 'security-final.log' ($PG + @('--test-path', 'tests/integration/db/test_r08_results.py::test_r08_corruption_fails_before_any_binary_response',
    '--test-path', 'tests/integration/db/test_r08_results.py::test_r08_revocation_blocks_cached_and_inflight_binary_pages',
    '--test-path', 'tests/integration/db/test_r08_results.py::test_r08_legacy_actual_native_fields_still_query_json_and_binary'))
$Workers = 'tests/integration/db/test_workers.py::'
$Protection = @('test_staged_files_stay_private_when_publisher_fails',
    'test_actual_connection_kill_rolls_back_result_and_artifacts',
    'test_cancellation_during_staging_wins_without_result',
    'test_revoked_identity_after_upload_cannot_publish',
    'test_commit_replay_has_one_result_and_checks_worker_identity',
    'test_actual_worker_entry_point_processes_one_job')
$Selected = @(); foreach ($Case in $Protection) { $Selected += @('--test-path', "$Workers$Case") }
PythonCheck 'publication-final.log' ($PG + $Selected)
PythonCheck 'lifecycle-final.log' ($PG + @('--test-path', 'tests/integration/db/test_lifecycle.py'))
PythonCheck 'recovery-final.log' ($PG + @('--test-path', 'tests/integration/db/test_recovery.py::test_real_backup_restore_preserves_results_and_reanalysis_without_duplicate_charge[2]'))
$HTTP = 'tests/integration/db/test_http_jobs.py::'
$Compatibility = @('test_result_query_pagination_masks_and_filter_errors',
    'test_sparse_match_query_pages_advance_under_scan_budget',
    'test_download_ranges_head_conditional_and_cross_scope',
    'test_corrupt_published_file_fails_before_download_headers',
    'test_current_token_revocation_prevents_reconnect_and_conditional_download')
$Selected = @(); foreach ($Case in $Compatibility) { $Selected += @('--test-path', "$HTTP$Case") }
PythonCheck 'compatibility-final.log' ($PG + $Selected + @('--test-path',
    'tests/integration/db/test_sdk.py::test_sdk_real_save_plan_idempotent_wait_slice_manifest_download',
    '--test-path', 'tests/integration/db/test_mesh_plans.py::test_boundary_mesh_installed_worker_original_member_queries[plane4-frame2d]'))
& .venv/Scripts/uv.exe build --wheel --offline --out-dir .tools/native-completion-r08 *> "$Out/wheel.log"
if ($LASTEXITCODE -ne 0) { throw 'Wheel build failed' }
$env:UV_PROJECT_ENVIRONMENT = '.venv-native'
& .venv/Scripts/uv.exe sync --locked --offline --no-dev --no-editable --extra sdk --extra s3 *> "$Out/sync-installed.log"
if ($LASTEXITCODE -ne 0) { throw 'Installed environment sync failed' }
& .venv/Scripts/uv.exe pip install --python .venv-native/Scripts/python.exe --offline --no-deps --force-reinstall .tools/native-completion-r08/fea_backend-0.1.0-py3-none-any.whl *> "$Out/install-wheel.log"
if ($LASTEXITCODE -ne 0) { throw 'Wheel install failed' }
$Python = '.venv-native/Scripts/python.exe'
PythonCheck 'installed.log' @('-I', 'scripts/smoke_installed.py')
PythonCheck 'installed-indexed.log' @('-I', 'scripts/smoke_r08_installed.py')
