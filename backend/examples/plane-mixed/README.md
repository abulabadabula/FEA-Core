# Offline mixed planar recovery acceptance

This new evidence set preserves earlier plane/production examples. Six actual installed
CLI request/result/check sets cover frame/truss + CST/Q4, both plane formulations and
single/double released beam recovery. `settings.json` explicitly enables mixed checking.
These are portable **offline** results; no plan/attempt/Worker publication is fabricated.

```powershell
.\.venv-m20-installed\Scripts\fea.exe plane-solve examples/plane-mixed/q4-frame-plane-strain.request.json > raw.json
.\.venv-m20-installed\Scripts\fea.exe plane-check examples/plane-mixed/q4-frame-plane-strain.request.json --result raw.json --settings examples/plane-mixed/settings.json
```

Affine parallel members have independently specified axial force 12 N (plane stress)
or 10.92 N (plane strain). Released beams check the closed-form midspan deflection
`-wL⁴/(192EI)` for fixed/pinned ends and `-5wL⁴/(384EI)` for two hinges, with explicitly
specified supports. The checker verifies both plane fields and complete member recovery.

`acceptance.json` binds actual full ordinary JUnit, explicitly selected real PostgreSQL
checks, four authorized immutable-revision observations, installed source parity,
Node/build logs and six installed CLI samples. Database observations demonstrate mixed
portability/checks and rejection by the explicitly selected plane engine on a service
configured for three engines; they do not claim
mixed production publication. Existing pure-plane and Native/Pynite Worker paths are
regressed separately in the same selected suite. Browser/full database acceptance is
not repeated in this substage.

Regenerate only this current evidence set after its checks complete, passing the
generator `--runtime-python`, `--run-dir` and `--pytest-dir`. Successful stopped test
database data must have been removed under the established retention policy. Historical
receipts and examples remain unchanged. See [semantics and limits](../../docs/plane-mixed-quality.md).
