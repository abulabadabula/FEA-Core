# Indexed static results (R08)

The numerical child writes `fields.bin` in the `fea-indexed-npy/1` format.
The parent verifies its complete checksum, frozen result/revision/plan/attempt,
compiled/mesh hashes, every decoded block and the directory before staging.
The existing single transaction publishes manifest, fields and raw artifacts.
Staged files are private. A failed database commit or cancellation cannot expose
a directory or block. Historical `jsonl/fea-result-field/1` results keep their reader.

The [format ADR](adr/0017-indexed-npy-result-packs.md) records the dependency and
access-pattern decision. No dependency or database migration was added.
The directory and all blocks are bytes of the existing fields artifact; GC and
backup use that same ownership edge. There are no independent untracked chunk
objects. A result tombstone hides queries, directories, blocks and downloads.
Conservative GC still retains referenced published results, including tombstones.

## Authenticated reads

All routes use `/api/v1/projects/{project_id}/results/{result_id}`:

- `GET /chunks`: artifact reference, trusted directory reference and block index.
- `GET /chunks/{block_number}`: one checksum-verified binary block.
- `POST /queries`: existing bounded JSON page; explicitly requesting
  `Accept: application/vnd.fea.result-slice.v1+binary` returns the same rows in a
  binary page. The SDK continues to request JSON.

Queries support field, case, source entity, analysis entity, mesh cell/hash,
components, inclusive member-station bounds, point indices and coordinate bounds.
They retain original row order and metadata. Component selection preserves nulls
and availability; station boundaries retain both sides of discontinuities.
Signed continuation cursors bind tenant/project/result, immutable checksum and
filters. Changing filters or results invalidates a cursor.

Each indexed read checks scope before and after the private storage window.
Local storage validates regular-file identity, exact total length, bounded seek
and window digest. S3 also binds its range to the object version and ETag;
only offline SDK contracts have been tested, not a target bucket.
Whole-file downloads and backups still verify the full artifact digest.

Binary responses include `X-Content-SHA256`. Query version ETags are weak and
representation-specific; a conditional request always reauthorizes before 304.
Responses use private/no-store. The browser keeps at most two pages (1 MiB total
wire weight) in memory, scoped to credentials/project/result/query/version.
It validates the digest, decodes little-endian float64 with DataView and uses a
module Worker for pages of at least 64 KiB. Abort cancels network reads and Worker
work; stale query generations cannot replace a newer result. Engineering values
are never converted to float32. No token or result cache is persisted to disk.

## Bounds and scope

Stored blocks: 128 rows/256 KiB; directory: 2 MiB/8192 blocks; pack: at most one
million rows, additionally constrained by the frozen output byte/row policies.
Each query scans at most 5000 rows/2 MiB of blocks, plus the separately bounded
directory, and returns at most 1000 rows/512 KiB. A block is decoded only after
its checksum is verified. Object arrays, pickle, nonfinite values, compression,
inconsistent masks/shapes and truncated/trailing payloads are rejected.

The solver and normalizer still construct their existing bounded result objects.
Only pack writing and parent verification are incremental. Storage-only repeated
native rows measure allocation behavior without representing a larger FE model.
Actual numerical-child OS peak memory and output bytes are recorded separately.
These checks do not establish engineering-scale performance or fix the open R02
Windows reliability issues. Linux runtime and cloud operation remain unverified.
Mode/time/step semantics are reserved in the ADR; production dynamic data is not
enabled by this static storage change.
