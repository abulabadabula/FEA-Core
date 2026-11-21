"""Read-only admission diagnosis; exact reference helpers do not alter solver routing."""

import json
import sys
from pathlib import Path

from scipy.sparse import diags

from fea_backend.domain.advanced3d import MassDefinition, ModalSettings
from fea_backend.errors import BackendError
from fea_backend.native_policy import imported_vendor_modules, install
from fea_backend.postprocessing.modal_sparse_inverse_bound import exact_factor_inverse_norm
from fea_backend.postprocessing.modal_sparse_reference import _exact_reconstruction_residual
from fea_backend.solvers.native.advanced3d.common import source_hash
from fea_backend.solvers.native.advanced3d.modal import solve_modal
from fea_backend.solvers.native.connected3d.verification import POLICY
from fea_backend.solvers.native.frame3d.verification import compiled
from tests.r13_bending_cases import document, mass


def main():
    install()
    results = []
    for count in [32, 64]:
        observations = []

        def trace(frame, event, arg, observations=observations):
            if not frame.f_code.co_filename.endswith("sparse_admission.py"):
                return None
            if frame.f_code.co_name == "_positive_bound" and event == "exception":
                if isinstance(arg[1], BackendError) and "lower" in frame.f_locals:
                    local = frame.f_locals
                    row = {
                        key: float(local[key])
                        for key in ("lower", "upper", "error", "one", "infinity")
                    }
                    try:
                        L, D = local["L"], diags(local["diagonal"], format="csc")
                        norm = exact_factor_inverse_norm(L, D)
                        residual = _exact_reconstruction_residual(local["permuted"], L, D, None)
                        row.update(
                            exact_inverse_norm=norm,
                            exact_stored_residual=residual,
                            diagnostic_separation=1 / norm - residual,
                        )
                    except BackendError as exc:
                        row["exact_diagnostic_refusal"] = exc.code
                    observations.append(row)
            return trace

        model = compiled(document(count), POLICY)
        sys.settrace(trace)
        try:
            result = solve_modal(
                model,
                MassDefinition.model_validate(mass(count)),
                ModalSettings(modes=3, method="reciprocal_sparse_coordinate/1"),
            ).result
            outcome = dict(status="solved", finite_modes=result.resolved_finite_modes)
        except BackendError as exc:
            outcome = dict(status="refused", code=exc.code)
        finally:
            sys.settrace(None)
        results.append(dict(stations=count, **outcome, observations=observations))
    assert not imported_vendor_modules()
    Path(sys.argv[1]).write_text(
        json.dumps(
            dict(
                scope="Diagnostic stored-factor separation; not a completed admission certificate",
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
