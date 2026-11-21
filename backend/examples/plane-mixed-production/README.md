# M20 mixed production examples

Six synthetic installed-CLI examples cover CST/frame plane stress, Q4/frame plane
strain, CST/truss plane strain, Q4/truss plane stress, and single/double RZ releases.
Each contains a canonical model, PlanInput and actual shared ResultBundle. CLI
bundles are not database publications. The separate six real HTTP/Worker
publication observations in acceptance.json contain actual revision, plan,
attempt and artifact provenance from a disposable PostgreSQL run.

The generator requires a successful eight-case mixed follow-up and the complete
37-case baseline (36 passes and the recorded double-release test lookup failure).
It verifies that every baseline case has a passing observation across the two runs,
with no skipped/error cases. It retains both receipts and requires actual
installed sources and independently checked numerical values. Reproduce from
backend, using a completed successful scoped PostgreSQL run and its pytest temp
observation directory:

```powershell
.\.venv-m20-installed\Scripts\python.exe examples/plane-mixed-production/generate_evidence.py `
  --runtime-python .venv-m20-installed/Scripts/python.exe `
  --run-dir .pg-test/<successful-mixed-followup-run> `
  --baseline-run-dir .pg-test/run-48b2ec82cb404e1e8a16e1742e4162f0 `
  --pytest-dir <actual-pytest-run-directory>
```

The reusable installed environment must first be synchronized to the current
source with the existing offline wheel workflow. See the [stage note](../../implementation-notes/M20-mixed-production.md)
and [field/capability semantics](../../docs/plane-mixed-production.md). Old example
folders are historical evidence and must not be regenerated as current results.
M20 remains PARTIAL; additional plane/mixed postprocessing combinations and
envelopes are still rejected.
