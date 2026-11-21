# Worker examples and evidence

From backend/ with Python 3.12 and the locked environment on Windows:

```powershell
.venv/Scripts/python.exe examples/workers/solve_isolated.py
.venv/Scripts/python.exe examples/workers/solve_isolated.py --engine pynite-3d
.venv/Scripts/python.exe scripts/run_postgres_tests.py --test-path tests/integration/db/test_workers.py
```

The first two execute actual independent numeric processes and report measured resource usage,
normalized quality and file hashes. They do not publish DB results. The real DB suite covers the
complete worker command, frozen revision, Pynite 3D, local storage, publication, cancellation,
stale attempts and actual connection loss. Full startup/grants: [workers.md](../../docs/workers.md).

acceptance.json is extracted from successful actual JUnit and stopped PostgreSQL receipts by
generate_evidence.py, including test names and final source/migration hashes. It contains no
database password/URL, identity or storage key. Linux and actual S3 are explicitly outside this
receipt; tests for Windows processes are deselected on other hosts and do not count as passed.
