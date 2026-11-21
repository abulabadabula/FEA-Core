# Local runtime acceptance (M17)

`acceptance.json` is generated from completed test outputs, not handwritten success flags. It records the verified Windows local scope and retains `PARTIAL` for unverified deployment environments. The actual 3D solver remains pinned PyniteFEA 3.2.0.

From `backend`, install the locked SDK/Pynite/S3 runtime into a separate non-editable environment. Run `scripts/smoke_installed.py` in base and full installed environments, saving their JSON stdout as `.pytest_cache/m17-installed-base.json` and `.pytest_cache/m17-installed-full.json`. Save the ordinary suite's JUnit to `.pytest_cache/m17-ordinary.xml`.

Set `FEA_TEST_RUNTIME_PYTHON` to that installed Python, then run `scripts/run_postgres_tests.py --run-browser --timeout-seconds 1800` with an existing supported browser configured as in [client acceptance](../../docs/clients.md). The harness uses a new disposable PostgreSQL cluster. New runtime tests create separate empty installation databases, invoke actual installed CLI services, start two schedulers, execute native/Pynite jobs, stop/restart the worker and check readiness. Readiness fault tests separately verify DB-clock expiry and storage/version mismatch rejection. Existing queue, RLS, API, SDK and browser regressions remain in the same full suite.

After the harness reports success and stops PostgreSQL, generate the public receipt:

```powershell
python examples/runtime/generate_evidence.py --run-dir .pg-test/ACTUAL_RUN --pytest-dir ACTUAL_PYTEST_TEMP_DIRECTORY --runtime-python .venv-m17-installed/Scripts/python.exe
```

The generator requires zero failures/errors/skips, a stopped cluster, exactly two CLI numerical receipts and the expected real SDK/browser/runtime groups. It checks non-editable installation metadata, installed source/migration smoke results and hashes the current source tree, migration, OpenAPI, unchanged Pynite kernel and shared postprocessor. Private files and credentials are never copied into the public receipt. Temporary test directories and package environments remain ignored.

This is not evidence for a new Windows/Linux VM, Linux numerical isolation, real TLS/proxy, a built container, target cloud/OIDC/S3 or backup restoration. See [M17 implementation note](../../implementation-notes/M17.md) for failures, fixes and the final run.
