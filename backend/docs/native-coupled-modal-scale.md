Final S12 scope (2026-11-08): bounded same-inverse/subspace refinement fixes the reproduced large repeated-mode residual failure. Final927 native tests and three actual installed-Worker PG cases pass; the guided coupled160/repeated240 fixtures publish verified complete groups, while a truncated group refuses/no publication. See [ADR0024](adr/0024-bounded-sparse-subspace-refinement.md) and [R13 scope](../../plans/native-completion-2026-11-01/implementation-notes/R13.md). Initial failed trial retained; all tolerances and caps unchanged.

# Guided parallel-chain modal scale fixtures (R13-S12)

These are explicitly specified physical test structures, not engineering buildings or a new universal admission range. Every free station has one axial UX translation; its five nonaxial DOFs are physically restrained, and both roots are fixed. No restraints or masses are inserted into user models.

## Structure and independent spectrum

Two length3m chains lie along global X at Y=0 and Y=1m. Their longitudinal members have EA=2e9N. All sections use explicit Iy=Iz=8e-6m⁴, J=1e-5m⁴ and E=200e9Pa. Total explicit nodal mass240000kg is divided equally among2N free stations; density self mass is disabled. In the coupled fixture a transverse frame joins each station pair. Its end rotations are physically fixed. The cubic transverse field with zero end slopes gives strain energy (EI/2)*integral(v_double_prime²) dx=6EI*(u_a−u_b)²/s³, hence UX transverse stiffness c=12EI/s³, where s=1m. Equal Iy/Iz avoids reliance on a particular local transverse-axis choice. The longitudinal members contribute only axial stiffness to this motion subspace.

Let k=EA*N/L, m=M/(2N), and T_N be the tridiagonal matrix with diagonal2 except final diagonal1 and off-diagonals−1. In chain ordering [a,b], the reduced system is

K=[[k*T_N+c*I,−c*I],[−c*I,k*T_N+c*I]], M=m*I.

For theta_j=(2j−1)pi/(2N+1), q_j(i)=sin(i*theta_j), the symmetric branch [q_j,q_j] has lambda_j=4k/m*sin(theta_j/2)²; the antisymmetric branch [q_j,−q_j] has lambda_j+2c/m. With crossmembers absent, c=0 and each frequency is exactly repeated. The oracle sorts complete branches and rejects its own truncated group request. It never derives expected values from the production eigensolver or another FE engine.

Adding fixed-stiffness crossmembers at more stations changes coupling density, so different N coupled fixtures are not presented as a mesh-convergence study. The analytic formula is for each specified discrete structure.

## Shapes and mass invariants

Repeated eigenvectors can rotate within their eigenspace. Tests compare both orthogonal projection directions and the returned basis Gram matrix against an independent analytic group basis; per-vector sign or polarization is not assumed. With constant station mass, Euclidean and mass orthogonality differ only by the scalar m.

For an individual returned free vector v, modal mass=m*sum(v²), participation=sum(v)/sum(v²), effective mass=m*(sum(v))²/sum(v²). For a group with Euclidean-orthonormal analytic basis B, total X effective mass=m*norm(Bᵀ*ones)² is invariant under basis rotation. All fixed physical components remain zero. These independent scalar checks accompany the complete production shape/residual/orthogonality/coverage/provenance gate, not a substitute for it.

The result service must return complete float64 shape pages, no more than1000 rows each, through private/no-store authorized requests. Tests compare node/DOF identities and record subspace, eigenvalue and group effective-mass errors.

## Selected profile and interpretation

The coupled fixture has80 stations per chain:160 reduced DOFs,972 physical DOFs and240 members. The uncoupled repeated fixture has120 stations per chain:240 reduced DOFs,1452 physical DOFs and240 members. Success requests four modes. The negative repeated request asks for one mode and must fail with MODAL_REPEATED_GROUP_TRUNCATED without publication. Requests keep60s wall/CPU and512MiB memory; no larger wait or tolerance is introduced to make a case pass.

Run from backend with the audited native interpreter and a fresh evidence namespace:

```powershell
$env:FEA_NATIVE_EVIDENCE_STEP='R13'
$env:FEA_NATIVE_EVIDENCE_RUN='S12'
$env:FEA_TEST_RUNTIME_PYTHON=(Resolve-Path .venv-native/Scripts/python.exe).Path
.venv/Scripts/python.exe scripts/run_postgres_tests.py --test-path tests/integration/db/test_r13_coupled_scale.py --timeout-seconds 600
```

The600s timeout bounds the whole disposable PG profile; each job retains its original process limits. The initial S11 wheel was byte-checked before reuse, then the larger repeated case exposed a physical-residual failure. S12 adds one bounded inverse/subspace refinement; new app bytes require a fresh source301 wheel audit with the same migration resources and34 dependency versions. See [ADR0024](adr/0024-bounded-sparse-subspace-refinement.md). Real process peak/time/output, observed phases, finite rank, independent reference input/fill/factor counts and actual publication states are recorded. No ARPACK iteration count is inferred from these quantities; public solver/admission/range-iteration diagnostics remain separate work.

Small4/12/40-station cases and truncated-group checks pass before the initial installed run. The reproduced120-station repeated case is an additional regression after the residual refinement. Final actual profile evidence and remaining scope are recorded in [R13 implementation note](../../plans/native-completion-2026-11-01/implementation-notes/R13.md) and [S12 receipts](../examples/native-completion/R13/S12). The prototypes use guided axial motion even though crossmembers bend; they do not qualify arbitrary free-rotation frames, MPC/general mass nullspaces, dense-fill buildings, other platforms or an SLA. R13 remains PARTIAL.
