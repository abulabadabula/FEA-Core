S11 update (2026-11-07): exact sparse stored-factor residual arithmetic supersedes the historical S10 refusal for the specified480-coordinate chain. It now passes strict installed Worker publication under the original60s budget, with full analytic/shape/mass checks. Brackets/tolerances/public caps are unchanged; general scale is still unqualified. See [ADR0023](adr/0023-exact-sparse-factor-residual.md) and [current R13 scope](../../plans/native-completion-2026-11-01/implementation-notes/R13.md). The S10 observations below remain historical evidence.

# Reproducible sparse-modal scale measurements

R13-S10 uses an explicitly specified axial-chain fixture, not an engineering building or a new admission limit. The installed Worker must execute both `reciprocal_sparse_coordinate/1` and experimental independent `sparse_inertia/1`; all complete modal quality and parent/publication checks remain mandatory. Default verification stays dense.

## Physical specification and independent expectations

Length L=3m, EA=200e9Pa*0.01m²=2e9N, total explicit concentrated mass M=240000kg. At N equally spaced free stations, each mass is M/N. The origin is fixed in all six DOFs. Every other station is physically restrained in UY/UZ/RX/RY/RZ, leaving actual global UX translations. This is a specified axial-motion fixture; these supports are not inserted into user models. No density, gravity, weak springs or fictitious inertia is inferred.

With h=L/N and m=M/N, the independently known reduced K is EA/h times the tridiagonal matrix with -1 off-diagonals, diagonal2 except the final diagonal1. M_reduced=mI. For mode j:

- theta_j=(2j-1)*pi/(2N+1).
- q_i=sin(i*theta_j), i=1..N; normalize by the maximum absolute component with its sign.
- lambda_j=4(EA/h)/m*sin(theta_j/2)²; f_j=sqrt(lambda_j)/(2pi).
- modal mass=m*sum(q_i²), participation=sum(q_i)/sum(q_i²), effective mass=m*(sum(q_i))²/sum(q_i²).

The interior difference equation follows from the sine addition identity. The final equation requires sin((N+1)*theta)=sin(N*theta), giving these theta values. Equal absolute maxima can select opposite valid global signs in floating point: shape comparison permits one global sign; participation comparison uses absolute value. Modal/effective mass and frequency are sign invariant. Fixed components must remain zero.

Keeping total mass and length fixed gives the continuum limit f_j=(2j-1)/(4L)*sqrt(EA*L/M). The discrete mass rule converges to this uniform rod as N increases. This is not a density-derived beam-bending or consistent-mass mesh study.

## Execution and interpretation

Run the opt-in PostgreSQL test runner with the audited native interpreter in `FEA_TEST_RUNTIME_PYTHON`, and a new `FEA_NATIVE_EVIDENCE_RUN` so earlier evidence stays immutable:

```powershell
$env:FEA_NATIVE_EVIDENCE_STEP='R13'
$env:FEA_NATIVE_EVIDENCE_RUN='S10'
$env:FEA_TEST_RUNTIME_PYTHON=(Resolve-Path .venv-native/Scripts/python.exe).Path
.venv/Scripts/python.exe scripts/run_postgres_tests.py --test-path tests/integration/db/test_r13_scale.py --timeout-seconds 900
```

The900s timeout bounds the whole five-case disposable database test profile. It does not change any job's process limits. The64/240 success fixtures and480 capacity probe retain60s requested wall/CPU budgets and512MiB memory. The wall probe requests30s; a completed analysis within budget must still pass every mathematical check. If the child is capped, require its actual WALL_TIME_LIMIT measurement. If it finishes but the parent publication deadline expires, require the actual queue reaper, the reaped job ID and no publication; never relabel this as an OS timeout. Cancellation is sent through the actual job service at observed postprocessing. Deadlines settle through the real queue reaper. A capacity probe must either pass every analytic/quality check, or verify an explicit wall-limit or inertia-uncertainty refusal with no publication. A numerical refusal is a passing protection check, never qualification of that matrix size. Other errors fail the check.

Per-case receipts retain the frozen plan, physical inputs via deterministic fixture source, independent expected spectrum/shapes/mass, actual phase observations, real process wall/CPU/peak memory/output, complete report nnz/fill/factor count, final state and publication outcome. Successful runs query every shape page through the authorized private/no-store API and compare physical DOFs in float64. Phase observations are parent timestamps, not per-kernel CPU profiling. A cancellation phase marker does not establish the exact pivot instruction interrupted. No new in-kernel OOM or solver-iteration-count evidence is implied.

See [R13 implementation scope](../../plans/native-completion-2026-11-01/implementation-notes/R13.md) and [S10 receipts](../examples/native-completion/R13/S10). Final measured results and remaining limitations are recorded in the implementation scope after the run. R13 stays PARTIAL; these fixtures alone do not qualify arbitrary scale, other topologies/mass nullspaces/platforms or formal interval certification. Application source, defaults, numerical tolerances, worker budgets and UI are unchanged in this measurement increment.


## Observed numerical boundary

The initial480-coordinate installed run reached postprocessing and refused with `MODAL_SPARSE_REFERENCE_UNRESOLVED`, not a process-limit error. A read-only trace of the independent analytic reference reproduces this in both geometric and frozen-DOF order, at the first lower eigenvalue shift (about6839.629175rad²/s², third factorization). In geometric order, the reference's normalized separation1/inverse_bound is about1.050e-14 while its total reconstruction/formation uncertainty is3.566e-14, leaving gap−2.516e-14. The frozen order gives the same conclusion. Thus the existing guard cannot resolve inertia at that shift. This does not imply a physical mechanism or eigensolver nonconvergence.

The regression retains this refusal, without changing tolerance, bracket width, budgets, ordering or application source. A future improvement needs independently justified tighter error accounting and requalification, not a larger permitted error or silently trusted eigenpair. Two coordinates alone do not define a universal size threshold: conditioning, coupling and factor structure matter. The initial test failure (wrongly expecting only a wall-limit code) and its failed database are retained separately from the corrected final protection profile.


The second full profile exposed the parent-deadline branch: the child completed in26.984s inside its28.878s process cap, while parent validation/publication exhausted the30s frozen job deadline. The real queue reaper settled the job as WALL_TIME_LIMIT without publication. The original OS-only assertion failed; that trial/database is retained. The corrected harness distinguishes child OS wall exhaustion, parent frozen-deadline refusal and genuinely completed publication within budget. No duration, timer, clock, lease or physical output is fabricated to force a refusal. Host scheduling variation is retained as evidence rather than converted into a latency guarantee.
