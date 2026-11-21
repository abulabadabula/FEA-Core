# ADR 0010: independent native spatial frame engine

The user's 2026-10-28 request resumes M24 and supersedes earlier deferral for this
conversation. Scope is the native three-dimensional kernel and necessary backend
adapter/contract/registration/postprocessing integration only.

Extract and verify the user's beam mechanics in a stateless numerical module.
Use the existing canonical SI compiler, sparse solver, frozen plans, Worker and
shared quality/result contracts. Register `native-3d` separately, with native raw
identity and cut-section signs; no Pynite dependency or wrapper inheritance.
Retain Pynite and old frozen results/plans for compatibility and independent comparison.

Release the verified spatial EB linear-static subset. Keep Timoshenko stiffness
as an explicitly parameterized low-level function until section/formulation,
loads, recovery and shared quality contracts are independently verified.
Do not import legacy Flask/database code or silently activate shell/dynamics/MPC.
Do not change defaults of existing models/formulations or rewrite unrelated code.

Shared result protocol remains stable. Native raw extends the existing portable
spatial DTO with validated engine/schema/sign tuples; Pynite default serialization
is unchanged. The shared postprocessor implementation pin intentionally changes
with the new explicit sign translation; old plans retain exact-pin failure semantics.

See [native scope and migration](../native-3d.md) and [M24 evidence](../../implementation-notes/M24.md).
