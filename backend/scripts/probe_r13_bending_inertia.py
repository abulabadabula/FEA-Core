"""Observe actual inertia bounds without altering arithmetic; timings are diagnostic only."""

import json
import sys
from pathlib import Path

from fea_backend.domain.advanced3d import MassDefinition, ModalSettings
from fea_backend.domain.modal import ModalInput, ModalRawResult
from fea_backend.errors import BackendError
from fea_backend.native_policy import imported_vendor_modules, install
from fea_backend.postprocessing.modal import verify_modal_result
from fea_backend.postprocessing.modal_inputs import contract_hash, freeze_modal_inputs
from fea_backend.solvers.native.advanced3d.common import source_hash
from fea_backend.solvers.native.advanced3d.modal import solve_modal
from fea_backend.solvers.native.connected3d.verification import POLICY
from fea_backend.solvers.native.frame3d.verification import compiled
from tests.r13_bending_cases import document, mass


def main():
    install()
    observations = []
    for count in [8, 16, 32]:
        bounds = []

        def trace(frame, event, arg, bounds=bounds):
            if not frame.f_code.co_filename.endswith("modal_sparse_reference.py"):
                return None
            if frame.f_code.co_name != "inertia":
                return None
            failed = event == "exception" and isinstance(arg[1], BackendError)
            resolved = event == "return" and isinstance(arg, tuple) and len(arg) == 3
            if failed or resolved:
                data = frame.f_locals
                bounds.append(
                    dict(
                        shift=frame.f_back.f_locals.get("shift"),
                        gap=float(data["gap"]),
                        error=float(data["error"]),
                        inverse_bound=float(data["inverse_bound"]),
                        exact_residual=float(data["difference"]),
                        formation_error=float(data["extra_error"]),
                        exact_inverse_refinement="exact_inverse_bound" in data,
                        resolved=resolved,
                    )
                )
            return trace

        model = compiled(document(count), POLICY)
        definition = MassDefinition.model_validate(mass(count))
        settings = ModalSettings(
            modes=3, method="reciprocal_sparse_coordinate/1", verification="sparse_inertia/1"
        )
        frozen = freeze_modal_inputs(
            model, ModalInput(case_id="modal:1", mass=definition, settings=settings)
        )
        result = solve_modal(model, definition, settings).result
        sys.settrace(trace)
        try:
            quality = verify_modal_result(
                model, frozen, ModalRawResult(input_hash=contract_hash(frozen), result=result)
            )
            outcome = dict(status=quality.status)
        except BackendError as exc:
            outcome = dict(status="refused", code=exc.code)
        finally:
            sys.settrace(None)
        observations.append(dict(stations=count, **outcome, bounds=bounds))
        print(
            count,
            outcome,
            "refined",
            sum(v["exact_inverse_refinement"] for v in bounds),
            flush=True,
        )
    assert not imported_vendor_modules()
    Path(sys.argv[1]).write_text(
        json.dumps(
            dict(
                scope="Read-only trace of actual factor bounds; not Worker resource evidence",
                vendor_modules_imported=imported_vendor_modules(),
                runtime_source_hash=source_hash(),
                observations=observations,
            ),
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
