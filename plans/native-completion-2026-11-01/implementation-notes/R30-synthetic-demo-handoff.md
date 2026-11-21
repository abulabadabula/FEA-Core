# Synthetic demonstration handoff

2026-11-17. **PREPARED_IMPORT_VALIDATED**, not a new solve or user acceptance.

The user has no representative model or separate test machine available. This
continuation prepares an importable, labelled synthetic project using the existing
R05/R14 cantilever fixture. Files and the walkthrough are in
`backend/examples/demos/windows-local-cantilever-2026-11-17`.

The project includes explicit modal mass/settings and a saved response-spectrum
definition; it carries no trusted result, account credential or server job ID.
Separate typed inputs and elementary analytical reference values are supplied.
The production importer accepts the source and retains modal/spectrum metadata.
Calculated frequency, base-FY and tip-peak references match the existing qualified
R14 map/browser receipt. The manifest binds fixture/helper/receipt provenance and
all five delivered file hashes, including the walkthrough.

No numerical solver, PostgreSQL, frontend or browser suite was rerun. Initial
generator import ordering failed Ruff; moving policy installation/imports into
the entry point resolved it without changing generated physics. Final Ruff,
import validation, reference comparisons and delivered hashes pass.

No application, schema, dependency lock, release binary, source fixture, main
runtime or user database changed. Existing release declarations and prior sealed
acceptance handoff remain unchanged. Own-model acceptance stays
NOT_RUN_PENDING_MODEL; clean OS/VM stays BLOCKED_NOT_RUN and full G1 stays closed.
The demo can be tried manually in an isolated installation when desired; no new
execution is represented as already performed.
