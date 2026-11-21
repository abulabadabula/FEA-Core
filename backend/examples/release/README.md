# M18 local release evidence

This is a historical M18 receipt. Current local recovery checks and evidence are
in [M36 recovery](../recovery/README.md); do not regenerate this receipt from a
later source tree. The commands below describe the original M18 workflow.

`acceptance.json` and `benchmark.json` are generated from completed local runs. They certify only their recorded component scope. `g1_release_allowed` remains false and M18 remains PARTIAL while deployment, Linux isolation and M36 recovery gates are outstanding.

Use [the release commands and matrix](../../docs/release/README.md). After freezing source, run ordinary JUnit, base/full non-editable installation smoke, the fixed concurrent benchmark and the full opt-in PostgreSQL/browser suite with `FEA_TEST_RUNTIME_PYTHON` pointing to the clean installed runtime. Then generate:

```powershell
python examples/release/generate_evidence.py --run-dir .pg-test/ACTUAL_RUN --pytest-dir ACTUAL_PYTEST_TEMP_DIRECTORY --runtime-python .venv-m18-installed/Scripts/python.exe
```

The generator requires a successful stopped-cluster receipt, zero failed/errored/skipped cases, both installed CLI receipts and actual named numerical/security/isolation/SDK/browser groups. It checks installation metadata, smoke outputs and the unchanged Pynite/M11 hashes against M17. It copies only the synthetic benchmark and sanitized aggregate evidence. Credential files, logs, raw JUnit and database URLs are never copied. Previous module receipts remain historical.

These are local artifacts; the CI workflow executes checks without uploading them. Synthetic XML unit tests verify the gate parser only and are not numerical evidence.
