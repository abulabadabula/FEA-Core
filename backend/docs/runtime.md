# Native Windows runtime (R22 Windows)

This runbook describes the current native-only Windows path. R22 overall remains PARTIAL until real Linux installation, process isolation and recovery are implemented and executed. The API-only Linux/container templates are not Linux worker acceptance. Native analysis needs no cloud account, Docker, Redis or LLM provider.

For the historical static engine/geometry/load/output/scale qualification and version/checksum handoff, use the [2026-11-06 S1 Windows/local review profile](release/S1-Windows-local.md). Later source/schema changes require current evidence; see the [S2/S3 gap audit](../../plans/native-completion-2026-11-01/implementation-notes/R30-S2-S3-gap-audit.md). A review wheel, static archive and locked base+SDK dependencies are separate from operator configuration. The selected milestone does not certify a clean-machine installer or target deployment; use explicit `--solver` flags to select only the reviewed engines.

## Package and PostgreSQL

Use Python 3.12 and the checked-in `uv.lock`. From `backend`, reuse the dedicated installation environment and install the base package with SDK support:

```powershell
$env:UV_PROJECT_ENVIRONMENT='.venv-native'
uv sync --locked --no-dev --no-editable --extra sdk
.venv-native/Scripts/fea.exe doctor --env-file .env.example
```

The `s3` extra is optional and requires separate target acceptance. Do not install the historical vendor extra. Retained interface files are not registered or executed by the native profile. A release wheel includes migrations and must match the reviewed source bytes; keep its checksum with the dependency lock and run receipts. The isolated interpreter (`python -I`) must resolve the installed package rather than a checkout/PYTHONPATH overlay.

Install an operator-managed PostgreSQL 17 instance. Bind a local cluster to loopback and use SCRAM authentication. PostgreSQL installation/startup is an operator prerequisite; `fea init` does not download PostgreSQL or start/replace a database cluster. The repository's `.pg-test` clusters are temporary acceptance fixtures, not a persistent installation or user database.

## Initialize an empty target

Create a new empty database. Set `FEA_INIT_DATABASE_URL` only in the operator process environment, using an account that owns that database and can migrate the schema/create roles. Never pass that URL on a command line, to the browser, or to a numerical child.

```powershell
.venv-native/Scripts/fea.exe init --directory C:\FEA\my-install --solver native-2d --solver native-3d --port 8000
.venv-native/Scripts/fea.exe doctor --env-file C:\FEA\my-install\.env
```

The parent directory must exist and the installation directory must be new. Existing files, symlinks/junctions and nonempty databases are rejected. Initialization migrates to the packaged head (`0027_material_static_diagnostics` in the 2026-11-16 checkout), provisions separate restricted API/queue roles and creates a random local identity. Compare the actual packaged head and reviewed migration evidence before use; an older wheel has its own head. Initialization protects the new directory/secret files before writing credentials. `initializing.json` marks incomplete initialization; nothing is silently dropped or overwritten after a failure. Repair forward as operator or choose a different empty target.

The private `.env` holds runtime DB credentials and absolute DATA_DIR. `credential.json` holds the local bearer and tenant/principal IDs; it is not printed. `installation.json` describes roles/schema/backup boundaries and is not a backup. Keep operator credentials separate, use the existing identity rotate/revoke commands, and protect CONNECT on other databases in a shared PostgreSQL cluster. Runtime roles cannot own tables, bypass RLS, create roles/databases or serve one another's process role.

## Run and observe persistent services

Run these in separate operator-managed processes/terminals, with private configuration and a different new absent stop marker for each process/restart:

```powershell
.venv-native/Scripts/fea.exe serve --env-file C:\FEA\my-install\.env --stop-file C:\FEA\api-1.stop
.venv-native/Scripts/fea.exe scheduler --env-file C:\FEA\my-install\.env --stop-file C:\FEA\scheduler-1.stop
.venv-native/Scripts/fea.exe worker --env-file C:\FEA\my-install\.env --stop-file C:\FEA\worker-1.stop
.venv-native/Scripts/fea.exe doctor --env-file C:\FEA\my-install\.env --check-services
```

`doctor` offline checks configuration, actual installed verified engines, isolation platform and worker/BLAS thread budget; unavailable requested engines or an invalid execution budget return exit 2. `--check-services` additionally observes actual PostgreSQL/schema/RLS, a private storage roundtrip and matching fresh worker/scheduler leases. It reports stable codes/flags without database passwords or tokens. Liveness (`/api/v1/health/live`) only confirms API process response. Readiness (`/api/v1/health/ready`) returns typed 200/503 service checks. `modeling_only` is distinct from analysis readiness. A stale/mismatched service or engine/storage fingerprint cannot satisfy readiness.

One API, numerical Worker and scheduler are distinct process roles. Multiple schedulers use the existing database job locks/fencing for reaping, not an in-memory leader/queue. Operational service leases expire after 15 DB-clock seconds and are renewed every 2 seconds; they do not replace job leases. `--once` performs one bounded operation and does not advertise a persistent service. Default API pool is 5 with no overflow and a 5-second acquisition bound; budget all API/worker/scheduler pools explicitly.

Create the selected process's stop marker to request shutdown. Preexisting markers or invalid/reparse parent paths are rejected before service startup. Worker shutdown stops claims, terminates its isolated active tree and settles interrupted work as bounded `WORKER_LOST` recovery. A committed result stays succeeded. On forced process death, Windows closes the Job Object and PostgreSQL lease/fencing controls retries; an old owner cannot publish a replacement result. Keep failed-attempt evidence and private unreferenced artifacts for the operator lifecycle tools. Do not remove or reinterpret old leases by hand during normal operation.

## Resources and frozen versions

Windows Job Objects assign the child at creation, constrain aggregate memory/CPU/process count, prevent descendant breakaway and kill the tree when the parent handle closes. The parent also bounds wall time, output/log bytes and cancellation grace. The numerical child receives isolated Python, canonical/frozen data and allowlisted temporary/BLAS settings; DB URLs, tokens, operator credentials, PATH and PYTHONPATH are absent. This isolates resource/lifetime for trusted installed code, not arbitrary user programs. See [worker boundary](workers.md).

Keep FEA_WORKER_PROCESSES times FEA_BLAS_THREADS within the actual logical CPU budget. Tenant/project queue concurrency, memory and reservations remain authoritative. No limit or tolerance grows automatically. Static report jobs reuse the same queue and their own fixed bounds; see [exports](static-exports.md).

For an update, drain/stop old Workers, retain/review exact pinned engine/adapter/verification compatibility, migrate through the separate operator procedure, start matching replacements and check readiness. Existing revision/plan/attempt hashes are immutable; unavailable pinned versions fail explicitly and are never silently replanned into another engine. Initialization is not an upgrade command.

## Browser and deployment boundary

The frontend is a separate static build. For local development its existing Vite `/api` proxy targets localhost:8000. For another public API origin, set only `VITE_FEA_PROFILE=local` and `VITE_FEA_API_URL` (plus an optional public tenant selector), then build. For a static host/proxy, configure routing/CORS/hosts separately. Never put database URLs, worker/operator credentials or service-role keys in VITE variables or static assets.

The existing connection and analysis panels show the public API origin, observed runtime checks and verified project engine capabilities. A typed 503 is shown as a service issue; editing remains available. Credentials remain in memory and reconnecting restores server tasks. Local API binding is loopback; LAN access needs the existing local-team/OIDC/HTTPS configuration. Cloud accounts, reverse-proxy/TLS deployment and real-user cutovers are separate unverified scope; see [deployment limits](../deploy/README.md). Use the [lifecycle runbook](lifecycle.md) for operator backup/isolated restore/GC.

## Fresh registry installation evidence (2026-11-16)

A new isolated runtime on this Windows host passed the
[fresh registry installation smoke](../../plans/native-completion-2026-11-01/implementation-notes/R30-registry-install-smoke.md).
All33 pinned base+SDK dependencies were downloaded from public PyPI with required
hashes/no cache/binary-only; the reviewed wheel was installed noneditable.
The installed-only audit checked34 distributions/386 app sources/416 packaged
resources/head0027/4,981 RECORD hashes. Actual installed init/API/worker/two
schedulers/native3D SDK/doctor/restart passed in one disposable-PG case82.49s.
The frontend archive's nine extracted files exactly match the reviewed build.

Tools are `scripts/registry_install_smoke.py` and `scripts/audit_registry_smoke.py`;
commands/reports/hashes are bound by
[smoke.json](../examples/native-completion/R30/registry-smoke-2026-11-16-a/smoke.json).
The installer refuses to overwrite its runtime; use a new attempt directory for
another run. It does not initialize a persistent user installation. The runtime
uses this host's existing Python/Windows prerequisites and PostgreSQL binaries;
clean OS/VM installation still needs a separately identified target. Main runtime,
user database, existing release declarations and full-G1 status are unchanged.
