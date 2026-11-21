R08（2026-11-05）：新静力fields采用`fea-indexed-npy/1`单文件包；其目录和所有NPY块都受原fields_artifact引用、全文件checksum、原子发布、tombstone、保守GC和备份清单保护。索引窗口读取不重复扫描全文件，但必须核对发布目录/块SHA并在窗口前后重新授权；原始下载与备份仍核对完整checksum。旧JSONL可继续读。详见[有界索引结果](indexed-results.md)和[ADR0017](adr/0017-indexed-npy-result-packs.md)。

# Private artifacts (M12)

Local storage, scoped metadata and application ports are implemented. S3 has an optional
adapter with offline SDK contract tests. **No target bucket has been accepted**: real
permissions, anonymous access denial, expiry, versioning and interrupted-network behavior
remain unverified. Local operation does not require S3 or cloud credentials.

`ArtifactDescriptor` exposes an opaque artifact ID, scope, MIME/format, state, actual length
and SHA-256. Only the private repository record contains its generated storage key and
store namespace. Clients never select paths, bucket keys or URLs. A namespace binds a blob
to its original local root or configured bucket/endpoint/region; changing configuration
does not silently reinterpret historical keys.

## Local lifecycle and transactions

`ArtifactService.stage` authorizes `analysis:submit`, reserves metadata in a short scoped
transaction, streams a new blob outside the transaction, validates numerical formats,
revalidates permission, and marks it staged in another short transaction. A revision link
also requires `model:read` and binds the actual immutable model/revision. M13 now validates
job-bound artifacts against the actual same-revision, live owned attempt before upload and
before staging, with scoped database foreign keys. Standalone attempt grouping when job_id
is null remains compatible; a grouping UUID is not an execution credential.

`verify_staged` compares actual bytes against immutable metadata. Staged artifacts cannot
be downloaded through `head`/`open_range`. Publication belongs to the M14 job/attempt fence,
quality gate and single result transaction. There is no public storage publish method.
The M12 database tests use a private repository transaction for generic diagnostic blobs;
they do not claim to implement result publication.

The lifecycle is uploading → staged → published, with failed/corrupt/deleting/deleted
branches. SQL triggers freeze content references and identity; CAS prevents stale state
updates. FORCE RLS scopes tenant/project, current credential, active parents and roles.
Results readers can see published metadata; staging owners and project managers have
restricted metadata access. Linked model access also follows existing model RLS, so
linked downloads require the model to remain visible.

Local blobs live under `FEA_DATA_DIR/artifacts`. A fresh same-directory `.upload-*` file is
flushed/fsynced, then linked atomically under an exclusive destination name; a competing
writer cannot replace an object. This requires hard-link support (verified on Windows
NTFS); unsupported filesystems fail explicitly. The temporary link is then removed. A
process killed during upload may leave an unpublished temporary file, but no formal blob
or downloadable metadata. M36 owns age/reference-aware orphan retention.

Keys have four UUID-hex segments and a fixed extension. Absolute/traversal/URL paths,
symlinks, junctions and multi-link files are rejected. The root must be private to the
service account: configure Windows ACLs or POSIX ownership/permissions before deployment.
The server does not protect against an OS administrator modifying files, nor concurrent
parent-directory replacement by a principal already able to modify the service root.

Reads use 1 MiB chunks. Local Range reads first hash the complete file through a single
descriptor, then seek and stream the selected bytes. Memory remains bounded; verification
cost is O(file size). Offsets/lengths are checked, end lengths clamped, and empty files
supported. `cleanup_unpublished_attempt` marks bounded, owner-scoped records deleting,
deletes exact keys outside transactions and marks deleted. Repeating it is safe; it never
enumerates published artifacts or recursively deletes directories.

## Arrays and content

Server `numpy_payload` writes NPZ to a spool that spills after 1 MiB. NPY 1/2 float32/64
arrays (up to four dimensions) are checked using bounded header/body reads, including
endianness and finite values. Object/pickle/structured/complex/integer arrays fail.
NPZ has ≤32 flat named NPY entries, bounded total decoded size, supported compression and
a maximum 1000:1 per-entry ratio. No archive extraction or `allow_pickle=True` is used.
Generated archives default to uncompressed to avoid rejecting highly compressible fields.
Numerical masks remain explicit JSON metadata until a separately versioned format extends
the array contract. JSON/bin content does not automatically become a validated result.

## Optional S3 adapter

Install `uv sync --locked --extra pynite --extra s3`; boto3 is pinned to **1.43.116**
(Apache-2.0), botocore **1.43.118**. The real lock resolves 67 packages; the SDK requires
python-dateutil **2.9.0.post0** instead of the prior 3.0.0. NumPy/SciPy/Pynite pins remain.
Configure backend, private bucket and region explicitly. Optional custom endpoints require
HTTPS except loopback test targets. Credentials use the SDK provider chain and never enter
descriptors/manifests or committed configuration.

Put uses `IfNoneMatch='*'` and a full SHA-256 checksum; completed objects are verified by
HEAD. ETag is opaque, never a content digest. Only a full-object server SHA-256 is accepted;
composite/absent checksums fail closed. Range GET binds HEAD's version/ETag and verifies
response identity/range/length; streaming bodies are always closed. Error details omit
bucket paths and SDK credentials. No public ACL is requested.

The default authorized proxy rechecks permissions for every new request. The private S3
operator port can generate an attachment URL for 1–60 seconds; this is bearer access until
expiry and is **not immediately revoked by application membership changes**. URLs are
never persisted. SDK signing tests only inspect parameters; actual expiry is unverified.

A target deployment must separately verify private/anonymous policies, conditional writes,
full-object checksums, ranges, versions, interruption, cancellation and real signature
expiry against that exact service. S3-compatible services are not assumed equivalent.

Official references: [SDK release](https://pypi.org/project/boto3/1.43.116/),
[conditional put/checksum](https://docs.aws.amazon.com/boto3/latest/reference/services/s3/bucket/put_object.html),
[HEAD](https://docs.aws.amazon.com/AmazonS3/latest/API/API_HeadObject.html),
[GET ranges](https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetObject.html).

## Verification

From `backend/`, run `uv run --no-sync pytest tests/integration/artifacts -q` for real
local files/arrays plus explicitly offline botocore contract tests, and
`uv run --no-sync python scripts/run_postgres_tests.py` for actual PostgreSQL migrations,
RLS, immutability, revocation, corruption, cleanup and linked-parent lifecycle tests.
Actual phase totals and remaining acceptance items are recorded in the M12 note/log.
