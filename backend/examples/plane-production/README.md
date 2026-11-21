# Pure-plane production acceptance

This new evidence set preserves earlier offline, freezing and quality examples.
`*.model.json` and `*.request.json` are synthetic SI models and real `PlanInput`
requests. `*.bundle.json` comes from the installed `solve-model --normalize` CLI,
using an actual frozen plan and the shared independent quality gate. These CLI
bundles are not database-published artifacts; their randomly generated plan/result
IDs are local execution context. The separate four real database observations in
`acceptance.json` bind actual HTTP/Worker publication, private artifacts and queries.

```powershell
.\.venv-m20-installed\Scripts\fea.exe solve-model examples/plane-production/q4-plane-strain.model.json --request examples/plane-production/q4-plane-strain.request.json --engine native-plane-2d --normalize --revision-id 00000000-0000-0000-0000-000000000014
```

The samples check 1200 Pa uniaxial tension, plane-stress SZZ=0 and plane-strain
SZZ=360 Pa, dimensionless strains, raw CST/Q4 points and shared location/mask
semantics. `verification.json` contains the actual analytical capability observations
and code hashes. `acceptance.json` records the complete ordinary suite and explicitly
selected database suite, installed source parity, Node tests and local build.
The database suite does not include this round's browser or full database acceptance.

Regenerate only this current evidence set after running the checks named by the
generator, passing `--runtime-python`, `--run-dir` and `--pytest-dir`. It validates
successful stopped/cleaned disposable data, JUnit and four real database observations
before writing the receipt. Earlier examples remain historical evidence.

M20 remains PARTIAL while mixed member/plane production recovery is pending.
See [production semantics and limits](../../docs/plane-production.md).
