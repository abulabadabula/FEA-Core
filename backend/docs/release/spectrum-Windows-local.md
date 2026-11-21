# Native Windows/local spectrum review scope

2026-11-16: **READY_FOR_REVIEW**, independently of the unchanged modal/history and
selected nonlinear declarations. Full G1 and overall R30 remain PARTIAL.

The [audit](../../../plans/native-completion-2026-11-01/implementation-notes/R30-spectrum-release-audit.md)
and [declaration](../../examples/native-completion/R30/S2-spectrum-Windows-local-2026-11-16/profile.json)
bind17 actual PG cases in nine passing spectrum profiles, including three Edge
workflows and current installed spectrum/CSV backup/restore. Reused ordinary2814
and frontend225 evidence still matches source and built assets. The consolidated
[review delivery](../../examples/native-completion/R30/spectrum-release-2026-11-16/delivery/delivery.json)
also includes the original S2/S3 scopes:102 distinct PG cases/30 profiles/15 browser
workflows. Browser cases are included, not additional.

From `backend` using the development environment, existing workspace evidence and
`PYTHONPATH=src`, reproduce only the gate checks:

```powershell
.venv/Scripts/python.exe -m scripts.prepare_spectrum_release
.venv/Scripts/python.exe -m scripts.check_spectrum_milestone --evidence examples/native-completion/R30/S2-spectrum-Windows-local-2026-11-16 --output examples/native-completion/R30/S2-spectrum-Windows-local-2026-11-16/milestone.json
.venv/Scripts/python.exe -m scripts.finalize_spectrum_release
```

The first command requires the existing fresh collection and successful receipts;
it starts no services or numerical tests. The last command rechecks all three
selected declarations and their full-G1 refusals and verifies the delivery bytes.
It does not overwrite old scope receipts. Operator parser tests explicitly load
the native hooks with `-p tests.conftest`; they live outside the ordinary test root.

The delivery directory contains the unchanged `fea_backend-0.1.0-py3-none-any.whl`,
`frontend-local.zip` and hash-pinned `base-sdk-requirements.txt`. Verify their SHA256
values against `delivery.json` before use. Migration head is
`0027_material_static_diagnostics`. The existing
[runtime runbook](../runtime.md) remains the operator reference; the review files
contain no operator credentials, private environment or database. Build/profile
remains explicit local with a same-origin API. Evidence references require the
workspace; a portable binary copy is not a portable evidence installation.

The selected output is statistical: unsigned, nonsimultaneous scalar peaks and
nodal translation samples on frozen undeformed geometry. Do not reconstruct a
simultaneous signed displacement vector or subtract nodal peaks for story drift.
Missing-mass correction,100/30,code spectra,static±spectrum envelopes,wall-pier
resultants,filled contours,expanded capacity,Linux/cloud and deployment are excluded.

An isolated installed wheel with seeded locked dependencies is qualified here.
A clean registry/VM installation smoke test is the next separate task. No real-user
cutover, deployment, persistent database upgrade or user acceptance is authorized
by these review receipts.
