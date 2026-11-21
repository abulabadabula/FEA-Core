"""Observe actual sparse-pair rejection metrics without changing any computation."""

import json
import sys
from pathlib import Path

import numpy as np

import fea_backend
from fea_backend.domain.advanced3d import MassDefinition, ModalSettings
from fea_backend.errors import BackendError
from fea_backend.native_policy import imported_vendor_modules, install
from fea_backend.solvers.native.advanced3d.common import source_hash
from fea_backend.solvers.native.advanced3d.modal import solve_modal
from fea_backend.solvers.native.connected3d.verification import POLICY
from fea_backend.solvers.native.frame3d.verification import compiled


def main():
    install()
    source, destination = map(Path, sys.argv[1:])
    data = json.loads(source.read_text(encoding="utf-8"))
    model = compiled(data["model"], POLICY)
    observations = []

    def trace(frame, event, arg):
        if (
            not frame.f_code.co_filename.endswith("sparse_pairs.py")
            or frame.f_code.co_name != "reciprocal_pairs"
        ):
            return None
        failed = event == "exception" and isinstance(arg[1], BackendError)
        passed = event == "return" and hasattr(arg, "residuals")
        if failed or passed:
            local = frame.f_locals
            observation = dict(code=arg[1].code if failed else "passed")
            for key in ["residuals", "values", "mu"]:
                if key in local:
                    observation[key] = np.asarray(local[key]).tolist()
            for key in ["orthogonality", "solves", "tolerance"]:
                if key in local:
                    observation[key] = local[key]
            observations.append(observation)
        return trace

    sys.settrace(trace)
    try:
        value = solve_modal(
            model,
            MassDefinition.model_validate(data["mass"]),
            ModalSettings(
                modes=4, method="reciprocal_sparse_coordinate/1", verification="sparse_inertia/1"
            ),
        )
        result = dict(status="passed", frequencies=[m.frequency_hz for m in value.result.modes])
    except BackendError as exc:
        result = dict(status="refused", code=exc.code, message=str(exc))
    finally:
        sys.settrace(None)
    assert not imported_vendor_modules()
    destination.write_text(
        json.dumps(
            dict(
                scope="Read-only diagnostic; traced timings are not Worker resource evidence",
                package=fea_backend.__file__,
                runtime_source_hash=source_hash(),
                result=result,
                observations=observations,
                vendor_modules_imported=imported_vendor_modules(),
            ),
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
