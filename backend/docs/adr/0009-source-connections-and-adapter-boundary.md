# ADR 0009: source connections and adapter equivalence

Date: 2026-10-28. Status: implemented bounded source inspection; M22 remains PARTIAL.

Use source incidence and explicit MPC declarations as the inspectable connection
contract. Keep discovery separate from whole-model capability matching and
numerical stability verification. A shared node has the union of understood
element DOFs, while direct coupling between attachments uses their intersection.
Retain local end releases and independent rotations. Geometry coincidence alone
does not change topology.

Shell and solid DOFs depend on an accepted formulation. Until that formulation,
load transfer, recovery and independent quality checks exist, use null for unknown
DOFs and reject those analyses. A 2D plane element cannot receive a nodal moment
through an invented drilling rotation. Eccentric rigid links require the explicit
Body/diaphragm kinematics and their original-system checks.

Keep one constraint owner. Native MPC paths transform and recover the system
once; the Pynite frame adapter does not accept those external reductions. Local
PyniteFEA 3.2.0 source inspection records public API signatures and source hashes
but does not certify equivalent MPC behavior. Dedicated method-name absence is
only an inventory observation. Spatial MPC and shell/solid capabilities stay
closed until an independent equivalence benchmark supports a precise rule.

The immediate consequence for M23 is a formulation assessment and bounded ADR
before any shell capability is added. This decision does not require replacing
the existing Pynite 3D frame kernel or starting deferred M24 work.

The report API uses existing model-read authorization, immutable revision loading,
bounded source processing, source/report hashes and authorization revalidation.
No persistence migration or new numerical engine is introduced. See
[contract](../connections.md) and [evidence](../../implementation-notes/M22-connections.md).
