# Local test data retention

The PostgreSQL harness creates a fresh loopback cluster in a newly named
`.pg-test/run-<uuid>/data`. It uses no existing database or operating-system service.
Earlier development retained every stopped cluster, which accumulated several GB.

The current runner removes only **its own newly created database data directory**
after a successful test process, positive test count, zero failures/errors/skips and
verified shutdown. It checks the exact resolved workspace/run/data paths, PostgreSQL
markers, absence of a live-cluster PID marker and absence of directory symlinks or
junctions before recursive removal. It never scans old runs for deletion or cleans
application `.fea-data`, backups, other PostgreSQL instances or source files.

`result.json`, `pytest.xml`, sanitized progress and startup logs remain in that run
for evidence. The receipt records `database_data_cleanup` and the actual
`database_data_retained` state. Failed, timed-out, skipped, incomplete, active or
unverified clusters remain available for diagnosis. A cleanup failure is recorded
explicitly; it is not reported as reclaimed space.

To retain a successful cluster intentionally:

```powershell
.\.venv\Scripts\python.exe scripts/run_postgres_tests.py --keep-database --timeout-seconds 1800
```

Without this flag, the current successful run's `data` is removed after shutdown.
The harness does not edit global power settings or terminate unrelated databases.
Numerical install checks reuse `.venv-m20-installed` for this substage instead of
creating another complete environment. Historical installation baselines and old
test clusters have not been bulk-deleted; they need a separate retention decision.

Filesystem tests cover actual removal, evidence preservation, other-run preservation,
failure/keep/active markers, wrong targets and a real Windows junction (symlink on
Linux). Real PostgreSQL acceptance additionally verifies the stopped cluster data
is gone while its JUnit and receipt remain readable. Linux static checks do not
constitute a Linux runtime acceptance.
