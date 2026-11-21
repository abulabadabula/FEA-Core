# Synthetic M07 compilation fixtures

- `cantilever.expected.json`: hand-derived 3 m cantilever mapping, constrained/free DOFs and the -1000 N nodal input; independent of the compiler implementation.
- `cantilever-settlement.json`: explicit supported UY=-0.002 m and RZ=0.01 rad settings. These prescribe inputs; they are not computed displacements.
- `cantilever.compiled.json`: actual offline CLI output for the M02 canonical cantilever and the above settings. Includes the frozen canonical input, indexed elements, loads, mappings and readiness limitations. It contains no solver output.

Reproduce from backend with `fea compile-model examples/canonical/cantilever.json --revision-id 00000000-0000-0000-0000-000000000007 --settings examples/analysis/cantilever-settlement.json`. This explicit UUID is a fixture identity, not a claim of a stored project revision. Real API compilation loads an authorized persisted revision instead.
