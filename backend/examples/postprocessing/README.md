# Shared normalization evidence

Run `uv run --no-sync python examples/postprocessing/generate_evidence.py` from backend
after `uv sync --locked --extra pynite`.

The generator solves the same synthetic plane cantilever through the actual native and
Pynite engines, freezes shared processing policy/code, and writes two actual normalized
bundles plus a small cross-engine baseline. The 3D model fixes out-of-plane DOFs; both
models use E=200GPa, A=0.01m², Iz=8.33e-6m⁴, L=3m, Fy=-1000N. Expected Uy is
-0.005402160864345739m and the positive-x cut root Mz is -3000N*m.

These results exercise numerical quality for a synthetic model. They are not persisted
jobs, customer results or structural design-code approval. Source/plan/raw/policy hashes
refer to the generating code; rerun after changing the shared processor. M09/M10's earlier
raw evidence remains a historical phase snapshot. Details and limitations are in
[postprocessing.md](../../docs/postprocessing.md).
