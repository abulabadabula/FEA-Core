# R11: frozen inputs and independent modal quality

R11-S2 integrates this gate into the opt-in [production backend](modal-production.md), including PG/frozen plans/isolated child/publication, typed queries/SDK and recovery. The existing local API/CLI also requires the gate. R11 remains PARTIAL for minimum UI and real browser acceptance. Component semantics below originated in S1.

`domain/modal.py` defines typed modal contracts, separate from static `ResultBundle`:

- `ModalInput`: an explicit case identifier, `MassDefinition` and `ModalSettings`.
  The local API uses `local:modal`; production must use a real frozen plan mapping.
- `FrozenModalInput`: source revision UUID/hash, compiled revision/hash and the
  digest of its complete contents, compiler/kernel/quality versions, implementation
  source hash, spatial reduction hash, optional existing frozen mesh reference,
  resolved mass contributions and physical/reduced DOF counts.
- `ModalRawResult`: a hash of that complete frozen binding plus the existing typed
  `ModalResult`. It bounds mode count to 256 and each shape to 6000 physical DOFs.
- `ModalQualityReport`: input/raw/source hashes and recomputed bounded metrics.
  A report cannot declare `passed` if any metric exceeds its limit.

The public OpenAPI/contracts and generated web client now include modal types. Static data formats remain compatible and SQL migrations are unchanged. Frozen input hashes differ from plan hashes and confer no publication authority. The existing plan service resolves/authorizes mesh references; this component checks their immutable lineage.

`postprocessing.modal_inputs.freeze_modal_inputs` resolves the mass contributions
against the compiled model. `postprocessing.modal.verify_modal_result` validates
the raw boundary, rebuilds the binding, and rejects changed revision, mesh,
compiled contents, constraints, mass, settings or implementation. It reassembles
trusted physical K and M, and applies the same exact T to each. It does not call
`solve_modal`, use its saved matrices, or trust its quality/participation scalars.

Checks include complete shape dimensions/indices, `phi = T q`, homogeneous
supports/MPC, maximum translation +1 normalization, eigenpair residuals,
frequency/period consistency, the requested *lowest* finite eigenvalues,
complete repeated-frequency groups, modal mass, signed participation factors,
effective mass, and mass/stiffness orthogonality. Represented, accessible and
captured directional mass remain distinct; unavailable ratios remain null.
Malformed or unbound output raises a typed error. Numerical discrepancies yield
a failed report; the local API raises `MODAL_QUALITY_FAILED` before returning it.

The reference spectrum uses NumPy's symmetric spectral inverse square root of
scaled positive-definite K, independently of the solver's SciPy triangular
whitening. Accessible mass is computed as `b.T M_r^+ b`, where
`b = T.T M influence`, using the positive range of diagonally normalized M_r.
With SPD K, that range spans all finite modes. Its rank must match the resolved
finite spectrum; unresolved ranges reject. This retains zero-mass coordinates
in elastic equilibrium without adding mass or weak stiffness. Physical K/M
assembly is shared, so analytical and independent small-system tests remain
essential; the verifier is not a second independent finite-element assembly.

The generic numerical operations follow the official
[NumPy symmetric eigensolver documentation](https://numpy.org/doc/stable/reference/generated/numpy.linalg.eigh.html)
and [Moore–Penrose inverse documentation](https://numpy.org/doc/stable/reference/generated/numpy.linalg.pinv.html).
Existing pinned NumPy/SciPy dependencies suffice; no package or lock changes.

Limits remain 600 reduced DOFs by default, 1200 explicitly, 256 modes, 6000
physical DOFs, 2000 elements and 32 existing compiled static cases. Cancellation
is checked between stages and modes; a single LAPACK call is not interruptible.
The independent dense pass adds work and has no engineering-scale performance
qualification. Results are normalized shapes (translations dimensionless,
rotations 1/m), never actual engineering displacements. Existing mass integration
limits in [the local advanced contract](native-advanced-3d.md) remain in force.

R11-S2 integrates these contracts into the verified plan/adapter/child/publisher and authorized queries/SDK. Next R11-S3 supplies the minimum request/result UI and actual browser verification; R12 adds full interaction. See the current production contract for the executed scope and frozen-mesh policy limits.
