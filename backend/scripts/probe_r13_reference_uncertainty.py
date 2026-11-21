"""Read-only installed reference diagnosis; traced timings are not resource evidence.

Reconstruct the specified analytic chain from its receipt and observe the
reference's own uncertainty values without changing its arithmetic or thresholds.
"""

import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy.sparse import diags

from fea_backend.errors import BackendError
from fea_backend.native_policy import imported_vendor_modules, install
from fea_backend.postprocessing.modal_sparse_reference import sparse_modal_reference
from fea_backend.solvers.native.advanced3d.common import source_hash


def main():
    install()
    source, destination = map(Path, sys.argv[1:])
    receipt = json.loads(source.read_text(encoding="utf-8"))
    n, total = receipt["count"], receipt["total_mass_kg"]
    k, m = 200e9 * 0.01 * n / 3, total / n
    diagonal = np.full(n, 2 * k)
    diagonal[-1] = k
    stiffness = diags([-np.full(n - 1, k), diagonal, -np.full(n - 1, k)], [-1, 0, 1]).tocsc()
    mass = diags(np.full(n, m)).tocsc()
    b = np.zeros((n, 3))
    b[:, 0] = m
    values = np.array([(2 * math.pi * v["frequency_hz"]) ** 2 for v in receipt["expected"]])
    keys = receipt["plan"]["execution"]["modal"]["dof_keys"]
    order = [int(node[1:]) - 1 for node, dof in keys if dof == "UX" and node != "n0"]
    assert sorted(order) == list(range(n))
    results = []
    for name, permutation in [("geometric", list(range(n))), ("frozen_dof_order", order)]:
        uncertainty = []
        resolved_bounds = []

        def trace(frame, event, arg, observations=uncertainty, resolved=resolved_bounds):
            if not frame.f_code.co_filename.endswith("modal_sparse_reference.py"):
                return None
            if frame.f_code.co_name != "inertia":
                return None
            failed = event == "exception" and isinstance(arg[1], BackendError)
            passed = event == "return" and isinstance(arg, tuple) and len(arg) == 3
            if failed or passed:
                local = frame.f_locals
                fields = [
                    "used",
                    "gap",
                    "error",
                    "inverse_bound",
                    "difference",
                    "magnitude",
                    "extra_error",
                    "row_length",
                    "row_sum",
                    "negative",
                    "fill",
                ]
                observation = {key: float(local[key]) for key in fields if key in local}
                observation["shift"] = frame.f_back.f_locals.get("shift")
                (observations if failed else resolved).append(observation)
            return trace

        sys.settrace(trace)
        try:
            result = sparse_modal_reference(
                stiffness[permutation, :][:, permutation], mass, b, values
            )
            outcome = dict(status="passed", factorizations=result.factorizations)
        except BackendError as exc:
            outcome = dict(status="refused", error_code=exc.code, message=str(exc))
        finally:
            sys.settrace(None)
        results.append(
            dict(order=name, **outcome, uncertainty=uncertainty, resolved_bounds=resolved_bounds)
        )
    assert not imported_vendor_modules()
    destination.write_text(
        json.dumps(
            dict(
                scope=(
                    "Observational analytic-reference diagnosis; not Worker timing or qualification"
                ),
                source_receipt=str(source),
                count=n,
                runtime_source_hash=source_hash(),
                vendor_modules_imported=imported_vendor_modules(),
                results=results,
            ),
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
