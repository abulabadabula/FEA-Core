# ADR 0008 — Optional pinned Pynite spatial raw adapter

Date: 2026-10-23. Status: implemented for review; project acceptance is separate.

Use PyniteFEA 3.2.0 (MIT) as optional `pynite` extra and engine `pynite-3d`. The existing
canonical model/compiler and SolverAdapter ports remain authoritative. Add only the tested
spatial Euler–Bernoulli linear subset, with a real analytical startup gate and exact installed
version/source evidence. Preserve default-empty allowlisting and lazy optional import.

Map compiled axes using the public T()/delete/add APIs, check actual child axes, retain J/G
and Iy/Iz, and never patch vendor internals. Explicitly opt into automatic physical-member
joining with a frozen setting; retain physical/source/child/station mapping in portable DTOs.
Only compiled loads are applied, including selfweight once. Every attempt owns its model.

Expose a separate raw schema through the existing RawResult, with absent fields omitted
for historical hashes. Record Pynite's public section signs and joint/internal-release
distinction. M11 owns shared normalization/quality; neither HTTP preview nor this adapter
can issue a passed ResultBundle. Unsupported features fail during capability/validation.

The upstream package imports pyplot via ShearWall. Accept the declared hard dependency
and document it; do not create figures, integrate renderers, install visualization extras,
replace modules or suppress package metadata. The base backend still installs without this
extra, verified with an isolated non-editable wheel.

See [public mapping, limits and conventions](../pynite-3d.md). This decision does not
authorize M11, M13/M14/M15 job execution or production deployment.
