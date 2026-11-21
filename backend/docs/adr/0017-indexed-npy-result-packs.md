# ADR 0017 — Indexed NPY result packs

2026-11-05, R08. Static result foundation; dynamic execution remains separate.

The access pattern is a page of one field/case, selected source or FE entities,
components, member stations, integration points or a mesh region. JSONL repeatedly
scans unrelated fields. NumPy is already pinned; Arrow/Parquet/Zarr would add
dependencies and overlapping formats before a production dynamic workload exists.

Use one immutable private **NPY pack**, `fea-indexed-npy/1`: bounded uncompressed NPY2
C-order `<f8` arrays with six slots per row, explicit component count and availability
in bounded UTF-8 JSON metadata. Missing slots store zero only behind their mask and
reconstruct as null. Object/structured arrays, pickle, compression and NaN/Inf are
prohibited. Values remain binary64; source/FE mapping, units, coordinates, local axes,
surface side and building controls retain the original ResultField metadata.

The 64-byte header stores magic/version, directory offset/length, row count and directory
SHA256. A bounded directory indexes block offsets/lengths/SHA256 and exact field/case/
entity/FE/mesh/component sets plus station/point/coordinate bounds. Original row order
is retained. Publication binds the directory in ResultHeader and checks every block
and index bound against decoded rows. Indexed reads verify header/directory against
published DB metadata and selected blocks against that directory. Whole artifact
downloads and backup still verify the complete checksum. Clients never supply a trusted
checksum or storage path. Local indexed reads do not hash the whole file per range.

Directory and blocks share the existing fields_artifact ownership edge. Atomic
manifest/fields/raw publication, tombstones, GC exclusions and backup inventory cover
every byte, with no new chunk objects or publication graph. Old JSONL results retain
their reader. Existing normalization still constructs a bounded ResultBundle; this
change is incremental storage encoding, not a claim of a streaming solver.

Budgets: 128 rows/256KiB per stored block, 2MiB directory, 8192 blocks, 64KiB row metadata;
query at most 5000 rows/2MiB blocks and 1000 rows/512KiB output. Record actual RSS, bytes
and inputs; small-model validation is not an engineering-scale performance promise.

The same NPY envelope carries negotiated binary pages on the existing query route.
Browser decoding is bounded, float64, abortable and uses a Worker for larger pages.
Identity/result/version memory caching requires fresh conditional authorization;
no permanent URL or disk cache. Current axis is static case. Reserved mode is a positive
one-based eigenmode; time is SI seconds on a frozen sampling axis; step is a zero-based
path ordinal within a case. These are future semantics, not production dynamic data.

The [official NPY specification](https://numpy.org/doc/stable/reference/generated/numpy.lib.format.html)
defines dtype, shape, endianness and stream-readable arrays; only its narrow numeric
subset is accepted. Memory mapping is optional. Target S3 permissions/performance and
Linux runtime remain separately unverified.
