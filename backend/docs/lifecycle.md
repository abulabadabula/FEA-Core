# Local lifecycle, backup and isolated recovery (R24)

This implementation covers PostgreSQL 17 plus private local artifacts. Operator commands require a separate privileged database account through `FEA_MAINTENANCE_DATABASE_URL`; API/queue credentials cannot obtain a global maintenance window. Windows has actual recovery evidence. Target S3, Linux recovery/isolation, large datasets, untracked temporary files and real-user cloud migration remain unverified or deferred. Full G1 remains blocked.

## Delete and retain

Existing project/model DELETE routes create tombstones. Current authorization/RLS immediately rejects new analysis and reads/downloads through deleted parents. Queue execution and publication revalidate that access; a revoked queued owner is rejected and releases its reservation, and a running owner cannot publish after parent deletion. This uses the existing cancellation/failure/fencing rules, not a second queue.

`DELETE /api/v1/projects/{project_id}/results/{result_id}` requires `project:manage`. It inserts an immutable, scoped result tombstone and returns 204. Summary/manifest/query/download access then returns 404, including subsequent download authorization checks. The immutable result, artifacts, job state, idempotency and accounting remain intact. A tenant owner can manage its tenant's projects under the existing role policy; a result ID cannot be transplanted into another project URL. No client-supplied user/tenant ID creates authorization.

| Data | Implemented retention |
| --- | --- |
| Models, source bytes, revisions and plans | Retain; no physical purge |
| Published result/raw/manifest objects, including tombstoned results and indexed NPY packs | Retain every manifest/field/raw reference, including a referenced object marked corrupt |
| Durable CSV/JSON export outputs | Retain every job output reference, including corrupt outputs and outputs whose source result is tombstoned |
| Input objects, frozen meshes and their generated-to-source mappings | Retain conservatively, including currently unreferenced inputs |
| Unpublished staged/failed/corrupt diagnostic/result/export attempt objects | Scoped GC after at least 24h, with no retained result/export reference or active/nonterminal owner |
| Upload reservations | Preserve non-job uploads; only a terminal job provides positive eligibility for an old upload reservation |
| Untracked `.upload-*` files, work directories, future display caches/studies | No automatic removal in this substage |
| Logs and backup sets | Operator-managed private retention; no automatic deletion or remote upload |

## Scoped GC

```powershell
fea gc --env-file C:\FEA\install\.env --tenant-id TENANT_UUID --project-id PROJECT_UUID
fea gc --env-file C:\FEA\install\.env --tenant-id TENANT_UUID --project-id PROJECT_UUID --apply
```

Default is dry-run. `--older-hours` is bounded to 24–87600 and `--limit` to 1–1000. The root comes from the installation's `DATA_DIR/artifacts`; no model/API field selects an arbitrary filesystem root. An explicitly supplied missing config fails before database access. The operator DB and runtime config must identify the same database. Maintenance serializes with backup/GC, locks writers and checks exact tenant/project, original store namespace, immutable keys, result references, export outputs and job ownership. Every nonterminal or unknown future job state is conservatively retained. It deletes only selected regular keys, never recursively removes directories, and writes operator-only audit. Dry-run also records audit but does not alter artifacts.

Unpublished deletion is repeatable after a partial failure. No retained result is made publishable by GC. A stalled non-job upload has no durable upload lease in this implementation, so it is preserved rather than guessed inactive. An actual inflight old upload is tested concurrently with GC. Before enabling future study/cache artifacts, extend reference/retention tests for those implementations.

The ordinary scoped attempt-cleanup service handles only diagnostics without a job owner. It retains job-owned and input objects; operator GC supplies the maintenance locks and dependency checks for job-owned cleanup. Paused studies, modal dependencies, time-history blocks and regenerable display-cache domains are not implemented in the selected static milestone. No such service or acceptance result is fabricated. New artifact kinds are outside the GC allowlist until their reference rules and recovery tests are reviewed.

## Backup consistency and bounds

Stop writers and settle running/cancel-requested jobs and uploads before backup. The command verifies quiescence; it does not kill user jobs. A session advisory lock serializes operator maintenance. SHARE locks on the FEA tables block writes while allowing readers and `pg_dump` ACCESS SHARE. A repeatable-read snapshot is acquired after locks and exported to `pg_dump`; retained immutable blob checksums and that snapshot describe the same locked consistency point. Contention/deadlock/timeout refuses the window with a stable error instead of proceeding unlocked. PostgreSQL's [locking semantics](https://www.postgresql.org/docs/17/explicit-locking.html) and [snapshot-capable pg_dump](https://www.postgresql.org/docs/17/app-pgdump.html) are the primary references.

```powershell
fea backup --env-file C:\FEA\install\.env --destination C:\FEA\backups\NEW_BACKUP --pg-bin "C:\Program Files\PostgreSQL\17\bin"
fea inspect-backup --source C:\FEA\backups\NEW_BACKUP
```

The destination parent must exist and the destination must be new, outside live DATA_DIR. The directory receives owner-only Windows ACLs/POSIX permissions before output. Keep backups outside the checkout and web roots. `.dump` and `.fea-backups/` are ignored by Git, but ignore rules are not access control or encryption.

The private backup contains `database.dump`, `objects/` and `manifest.json`. It excludes database-global login roles/passwords, source `.env`, plaintext bearer files, unrelated schemas and work/log/temp directories. The dump still contains sensitive tenant data and token hashes. Protect the whole backup and independently manage encrypted/offline copies; this CLI does not claim encryption, signatures, off-site durability or automated rotation.

The manifest records schema/app version, DB-clock `snapshot_at`, completion time, original logical storage identity, exact object keys/checksums/lengths, dump checksum/length and selected non-secret solver/queue/resource settings. Backup is bounded to 10000 retained objects and a combined 16 GiB archive/blob budget. Blob sizes are checked before copying and dump stdout is streamed with a byte cap and timeout. A partial backup retains `incomplete.json`; inspection/restoration rejects it. There is no automatic recursive cleanup.

Current schema `0012_result_exports` writes `fea-local-backup/2`. Its streamed reference inventory validates revision byte hashes, frozen plan hashes and mesh bindings, result descriptors and indexed-pack references, and durable export source/output/attempt bindings. It records revision/plan/job/result/indexed-result/mesh/export counts and a canonical dependency checksum. The exported DB snapshot and verified private objects are taken under the same maintenance window. Indexed blocks remain inside their original packs; no values are decoded, regenerated or rounded by backup. The inventory checksum covers the declared reference metadata, while the dump checksum covers the complete archived schema/data. Identity rotation and service-advertisement clearing intentionally occur after inventory comparison in restore.

RPO depends on the operator's backup cadence and writes after the recorded snapshot; no zero-loss or numeric RPO promise is made. Restore CLI reports measured preparation time, excluding server startup, manual review and subsequent analysis. The actual synthetic recovery timings are in the acceptance receipt; they are not an RTO SLA for large/user/cloud datasets.

## Isolated restore and identity boundary

Create a **new empty loopback PostgreSQL database** as the operator, then set the operator environment to that target. The supported local URL uses a portable ASCII database name and no query parameters; libpq-style database strings and endpoint overrides are rejected. Use matching PostgreSQL tools.

```powershell
fea restore --source C:\FEA\backups\NEW_BACKUP --destination C:\FEA\NEW_INSTALL --credential-id ORIGINAL_LOCAL_CREDENTIAL_UUID --pg-bin "C:\Program Files\PostgreSQL\17\bin"
fea doctor --env-file C:\FEA\NEW_INSTALL\.env
fea serve --env-file C:\FEA\NEW_INSTALL\.env
# Separate terminals:
fea scheduler --env-file C:\FEA\NEW_INSTALL\.env
fea worker --env-file C:\FEA\NEW_INSTALL\.env
fea doctor --env-file C:\FEA\NEW_INSTALL\.env --check-services
```

Use the local credential UUID from the separately protected original credential record; it must be eligible for existing explicit rotation. A restore never creates a new owner by guessing user identity or reactivates revoked accounts. Other identities/providers need explicit operator provisioning and target review.

Only restore trusted operator-generated backups. As [PostgreSQL documents](https://www.postgresql.org/docs/17/app-pgrestore.html), restoring an archive can execute source database code. Checksums detect accidental corruption, not an adversary who can rewrite both dump and manifest. There is no public upload-to-restore API or SQL sandbox claim.

Preflight validates manifest, paths and every checksum before target mutation. Restore refuses existing schemas/data, existing destination directories and nesting inside the retained backup. `pg_restore --single-transaction --no-owner --no-acl` restores FEA data; it never uses `--clean` or drops an existing database. Validation recomputes revision/plan hashes, validates result payloads/constraints and requires exact dump/object manifest agreement. New restricted API/worker roles are provisioned with the same rules as `init`.

The new private `.store-id` preserves the old logical namespace under the new artifact root, so immutable artifact references/payloads do not need rewriting. Old service advertisements are removed; active job ownership is refused in a quiescent backup. The selected local credential is rotated, other old tokens are revoked in the target, and external identity bindings are disabled pending target setup. The original database/configuration remains unchanged.

Historical idempotency, succeeded jobs/results and accounting are preserved. Pending analysis and export jobs retain their captured identity; after old credentials are revoked, a worker rejects that old authority and releases the reservation under existing queue rules. Submit a newly authorized request/key when needed. `worker --once` is one bounded queue pass: clearing a revoked candidate need not also process the next candidate in that pass. Continuous workers naturally continue their loop. Current recovery acceptance executes native engines only. Legacy vendor metadata can remain archived/readable under existing contracts; restore never enables an unavailable vendor engine or executes vendor analysis.

Review target settings before routing traffic: the generated local config restores selected queue/resource/solver limits and fresh credentials; target CORS/hosts, process counts, TLS/provider/storage and operator-managed secrets require explicit configuration. `incomplete.json` remains on any partial restore failure; no directory/database/role is automatically dropped. Inspect the isolated target and repair forward, or choose another new target. Successful restore does not certify a production deployment.

## Upgrade and existing-user migration

`0010_lifecycle` is additive; apply through the existing separate operator migration function, after a reviewed backup/quiescent window. API startup does not migrate. Supply the operator URL privately through `FEA_MIGRATION_DATABASE_URL`, then run from an installed backend environment:

```powershell
python -c "import os; from fea_backend.infrastructure.db.engine import make_engine; from fea_backend.infrastructure.db.migrate import upgrade; e=make_engine(os.environ['FEA_MIGRATION_DATABASE_URL']); upgrade(e); e.dispose()"
```

`init` and `restore` never overwrite an existing installation. Current packaged head is `0012_result_exports`. Known 0010/0011 source schemas retain their exact manifest epoch and version-1 backup format; restore verifies it and applies packaged additive upgrades only within the new isolated target, then validates the current reference graph. Current version-2 inventories must match before new roles, blob copies or credentials are issued. A failed reference comparison retains the restored database and incomplete marker for review. Other epochs require separate acceptance. Existing installations also need the new explicit table grants reviewed by their operator; migrations do not know private role names. API roles need SELECT/INSERT on `fea.result_tombstones` and the queue role needs SELECT; neither receives `maintenance_audit` access. Compare the current shared provisioning grants, keep all other restrictions, and use `doctor` before routing traffic.

Existing local JSON can use established canonical/2D/3D import profiles, draft validation, preview and CAS publication while preserving source bytes/hashes. Inspect units, missing properties and unsupported features before a new revision. Real Supabase project/account exports and the user's private 3D program have not been supplied; this module does not invent a cloud migration, merge identities or execute destructive cutover. Retain originals, preview changes and compare counts/hashes/permissions in an isolated target before any authorized switch.

In the existing frontend, reconnect with the newly issued target credential, open the original project, choose Tools → Save & Analyze → Restore server jobs, and select the original succeeded job. Results still belong to the frozen source revision. A result tombstone or revoked authority produces the real API error/trace and clears the transient slice/probe; retained private bytes do not confer browser access. There is no browser backup/restore/GC endpoint. Operator procedures are linked from the frontend's backend-connection documentation.

## Current Windows/local drill (R24)

The selected native static subset is READY_FOR_REVIEW; overall R24 remains PARTIAL. [R24 evidence](../examples/native-completion/R24/acceptance.json) binds 624 affected native tests, 128 frontend tests, the installed 283-source wheel, and 32 successful real PG executions across three profiles. The restored-target Edge check verifies old-token rejection, original server history/float64 values, and clearing the slice/probe after a real result tombstone. Failed GC and UI reproductions retain their separate reports and data. No current full-root, Linux or cloud acceptance is inferred.

| Native drill | Retained objects | Backup seconds | Restore preparation seconds |
| --- | --- | --- | --- |
| 2D indexed beam + CSV/JSON | 5 | 1.124 | 2.120 |
| 3D indexed beam + CSV/JSON | 5 | 1.034 | 1.895 |
| Generated plane mesh + indexed result + CSV/JSON | 6 | 0.960 | 1.631 |

These owned synthetic drills compare every block and both export checksums; source revisions/plans and query values remain equal. A queued export captured under old authority is rejected/refunded after target rotation. Both 0010 and 0011 source archives are separately restored/upgraded to 0012 without changing the source/archive. These preparation measurements do not establish an RPO/RTO target or include service startup/manual review.

## Measured local drill (historical M36)

The final synthetic run is recorded in [acceptance.json](../examples/recovery/acceptance.json). Each case retained three result objects, queried the restored result, rejected old credentials, preserved historical accounting and performed new analysis.

| Dimension | Backup seconds | Restore preparation seconds | Restored tip UY (m) |
| --- | --- | --- | --- |
| 2D | 1.559 | 3.079 | -0.00540216086435 |
| 3D | 1.584 | 3.241 | -0.005625 |

These observations exclude service startup/manual review and do not establish an RPO/RTO SLA. Targets remain operator inputs. Target cloud/Linux, large and real-user datasets require their own rehearsal; prior native Windows instability remains documented in the implementation note.

M19 adds SELECT/INSERT grants on `fea.model_proposals` and `fea.proposal_applications` for the restricted API role, without worker access. Read [the M19 upgrade and proposal guide](proposals.md); a real 0010 source/archive -> isolated 0011 upgrade -> new authorized proposal application is included in [M19 evidence](../examples/proposals/acceptance.json).
