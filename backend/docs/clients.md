# M16 clients and workspace integration

Install `fea-backend[sdk]` (or `uv sync --locked --extra sdk --extra pynite --extra s3` in this checkout). The SDK is `from fea_backend.sdk import FEAClient, SDKError`; it calls the implemented HTTP API and never starts a solver, opens a database or reads mutable editor state. Local opaque credentials and cloud bearer callbacks use the same transport. Errors expose only stable code/status/trace. Do not log request headers or credentials.

## Local frontend

Set frontend `VITE_FEA_PROFILE=local`; `VITE_FEA_API_URL` is an API **origin**, such as `http://127.0.0.1:8000`, or omit it for same-origin `/api/v1` (including a dev proxy). No Supabase settings are required. Explicitly allow the frontend origin in backend `FEA_ALLOWED_ORIGINS`; this includes same-origin POST requests. Start the API and separate worker using existing development commands in [api.md](api.md); production hosting/init/readiness belongs to M17.

The local login accepts an operator-issued token and tenant UUID. The server authenticates the token; the entered tenant is only a project-list/create selector. Credentials stay in memory. After page refresh, reconnect and open the workspace to restore server tasks. Browser storage contains project/dimension/principal-scoped model/branch/draft IDs, ETags, revision/plan/job IDs, submission key and last durable event sequence. It contains no token or result arrays. Geometry continues to use the existing local editor storage.

Use **Tools → Save & Analyze** in either FEA workspace. Save the model, choose a static case, review the frozen engine/version/budget/hash, then submit. The eight shared toolbar actions and left/right panel responsibilities remain intact. Status comes from actual events/jobs; no simulated percentage is shown. Results use the frozen revision/plan/hash and SI units. Editing/importing geometry leaves prior results bound to their original revision and displays an old-version notice. Result queries are bounded pages; null/unavailable components display `n/a`.

The 3D workspace uses the explicit `frontend-fea3d-workspace-v1` importer. It retains the complete original JSON and full property-library snapshot while compiling only sections assigned to frames. Unassigned catalog sections generate a retained-library warning. All physical elements remain present and validated. Used sections require reliable torsion data; circles/tubes use their existing analytic J rule, and other sections need sourced J. No `Ix+Iy` guess is introduced. Previous importer profiles keep their existing behavior. Pynite remains the temporary, pinned 3D engine.

SSE uses fetch with an Authorization header and `Last-Event-ID`. A broken connection/proxy falls back to authorized durable history and job polling. Access denial stops retries. Cancel aborts the server task; closing the panel only changes presentation. On uncertain submit acknowledgement, **Retry same submission** reuses the frozen plan and exact persisted key, including after edits or plan expiry. Resolve this submission before saving a different model. Branch and draft ETags protect repeated saves; conflicts retain local input and the durable draft.

## Existing cloud profile

`VITE_FEA_PROFILE=cloud` (also the default when `VITE_SUPABASE_URL` is already configured) retains Supabase email/password/session and legacy project CRUD. Supply `VITE_SUPABASE_URL` and the existing public `VITE_SUPABASE_PUBLISHABLE_KEY`. The Supabase client is imported/created only in cloud operations. Set `VITE_FEA_PROJECT_PROVIDER=api`, `VITE_FEA_TENANT_ID` and the API origin when using backend-owned cloud projects. The backend must be configured to validate that provider's bearer issuer/audience/JWKS and project memberships. Existing Supabase project IDs/data are **not automatically migrated**. Live cloud login, account migration and target OIDC deployment have not been accepted locally; protocol and build checks do not prove that deployment works.

## SDK and example

`FEAClient(origin, token_or_callback, timeout=15, retries=2)` supports create/list projects, model creation, `save_revision`, validation, planning, idempotent submission, jobs/events, cancellable bounded `wait`, cancel, summary/manifest, paginated `query_results` and checksum-verified `download_artifact`. Requests are bounded, redirects/environment proxies disabled, and tokens never enter URLs. Only reads, query, cancel and keyed submission retry; metadata writes do not repeat automatically.

Each branch owns one draft. Retain the `SavedDraft` ID/ETag via `save_revision(..., on_draft=callback)` **before publication**, and supply `draft_id`/`draft_etag` on subsequent saves. Also supply the latest publication's branch ETag and revision as base. A lost acknowledgement on a metadata write requires explicit recovery/comparison; it is not blindly retried. Download refuses an existing destination, verifies actual SHA/length, and removes incomplete temporary files. `wait(cancel_event=...)` cancels client waiting only; call `cancel()` to cancel the job. A timeout does not resubmit it.

With authorized API/worker/project and `FEA_ACCESS_TOKEN` in the environment:

```powershell
uv run --no-sync python examples/clients/run_analysis.py --project PROJECT_UUID --source examples/clients/cantilever-fea2d.json --profile frontend-fea2d-v1 --dimension 2 --state .pytest_cache/sdk-resume.json
```

For 3D use `cantilever-fea3d.json`, `frontend-fea3d-workspace-v1`, dimension 3 and a separate resume file. The example persists plan/key before submit, so restart reuses the same request. Resume files freeze the saved input; use a new file to analyze a new model. `run_analysis.py` is a development demonstration, not an operator initialization command.

## Reproduce validation

From backend: `python scripts/export_web_types.py --check` checks all 144 exported TypeScript aliases against the actual OpenAPI and 109 domain schemas. Regenerate with the same command without `--check`. Do not edit generated types.

Run ordinary backend tests and `scripts/run_postgres_tests.py` as documented in the backend README. Actual browser acceptance is explicit opt-in:

```powershell
# Build frontend with VITE_FEA_PROFILE=local first, then from backend:
$env:FEA_BROWSER_MODULE='ABSOLUTE_PATH_TO_INSTALLED_PLAYWRIGHT_PACKAGE'
$env:FEA_BROWSER_EXECUTABLE='ABSOLUTE_PATH_TO_EXISTING_EDGE_OR_CHROMIUM'
python scripts/run_postgres_tests.py --test-path tests/integration/db/test_web_workspace.py --run-browser --timeout-seconds 480
```

This uses synthetic models, a disposable real PostgreSQL instance, loopback Uvicorn, the actual built frontend and separate Windows numerical children. Test-only static mounting is not production hosting. All non-loopback browser requests are blocked. It checks both workspaces, queued-task refresh/re-auth, durable event resume/poll fallback, independent cantilever values, SDK/direct API/UI equality, old-result binding and full 3D library freezing. Browser dependencies are not production backend dependencies. Without opt-in the test is explicitly not collected/reported as unrun; it is never passed through a skip or fake browser. Linux isolation and live cloud acceptance remain separate.

## Source connection inspection

`FEAClient.check_connections(project_id, revision_id, settings=None)` returns a typed, source-bound connection report using model-read permission. It verifies the response revision and report hash. This read-only POST is retryable and never submits an analysis. See [contract](connections.md).
