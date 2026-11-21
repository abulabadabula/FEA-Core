"""R14-S1 local/installed replay; new output directory, analytical expected only."""

import argparse
import json
import math
from pathlib import Path

import numpy as np
from scipy.linalg import solve_continuous_lyapunov

from fea_backend.native_policy import imported_vendor_modules, install


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    install()
    from fea_backend.domain.advanced3d import MassDefinition, ModalSettings, SpectrumSettings
    from fea_backend.domain.modal import ModalInput, ModalRawResult
    from fea_backend.postprocessing.modal_inputs import contract_hash, freeze_modal_inputs
    from fea_backend.postprocessing.spectrum import freeze_spectrum_inputs
    from fea_backend.postprocessing.spectrum_reference import reference_correlation
    from fea_backend.solvers.native.advanced3d.common import source_hash
    from fea_backend.solvers.native.advanced3d.modal import solve_modal
    from fea_backend.solvers.native.advanced3d.spectrum import correlation
    from fea_backend.solvers.native.advanced3d.spectrum_api import run_verified_spectrum
    from fea_backend.solvers.native.connected3d.verification import POLICY
    from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled

    model = compiled(benchmark_model(), POLICY)
    analysis = ModalInput(
        case_id="modal:R14-S1",
        mass=MassDefinition(nodal=({"node_id": "node:j", "mass_kg": 1000},)),
        settings=ModalSettings(modes=3),
    )
    modal = freeze_modal_inputs(model, analysis)
    modal_raw = ModalRawResult(
        input_hash=contract_hash(modal),
        result=solve_modal(model, analysis.mass, analysis.settings).result,
    )
    records = []
    for method in ("SRSS", "CQC"):
        settings = SpectrumSettings.model_validate(
            dict(
                id=f"EQ:{method}",
                modal_combination=method,
                direction_combination="SRSS",
                excitations=[
                    dict(
                        direction="UY",
                        scale_m_s2=2.0,
                        extrapolation="reject",
                        function=dict(
                            id="F:1",
                            kind="response_spectrum",
                            damping=0.05,
                            points=[[0, 1], [100, 1]],
                        ),
                    )
                ],
            )
        )
        frozen = freeze_spectrum_inputs(model, modal, modal_raw, settings)
        checked = run_verified_spectrum(model, frozen, modal_raw)
        result = checked.raw.result
        expected = {
            ("nodal_displacement", "node:j", "UY"): 1000 * 2 * 27 / (3 * 200e9 * 8e-6),
            ("support_resultant", "global-origin", "FY"): 2000.0,
            ("support_resultant", "global-origin", "MZ"): 6000.0,
        }
        comparisons = []
        for key, value in expected.items():
            actual = next(
                v
                for c, v in zip(result.channels, result.peaks, strict=True)
                if (c.field, c.entity_id, c.component) == key
            )
            error = abs(actual / value - 1)
            assert error < 1e-10
            comparisons.append(
                dict(channel=key, expected=value, actual=actual, relative_error=error)
            )
        (args.output / f"{method.lower()}.verified.json").write_text(
            checked.model_dump_json(indent=2), encoding="utf-8"
        )
        records.append(dict(method=method, comparisons=comparisons, quality="passed"))
    omega = np.array([2.0, 2.03, 9.0])
    A, B = np.zeros((6, 6)), np.zeros((6, 1))
    for i, w in enumerate(omega):
        A[2 * i : 2 * i + 2, 2 * i : 2 * i + 2] = [[0, 1], [-w * w, -0.1 * w]]
        B[2 * i + 1] = 1
    covariance = solve_continuous_lyapunov(A, -B @ B.T)[::2, ::2]
    rho = covariance / np.sqrt(np.outer(covariance.diagonal(), covariance.diagonal()))
    errors = [
        float(np.max(np.abs(f(omega, 0.05, "CQC") - rho)))
        for f in (reference_correlation, correlation)
    ]
    assert max(errors) < 1e-10
    expected_frequencies = [
        math.sqrt(k / 1000) / (2 * math.pi)
        for k in (3 * 200e9 * 4e-6 / 27, 3 * 200e9 * 8e-6 / 27, 200e9 * 0.01 / 3)
    ]
    assert not imported_vendor_modules()
    (args.output / "modal.raw.json").write_text(
        modal_raw.model_dump_json(indent=2), encoding="utf-8"
    )
    (args.output / "acceptance.json").write_text(
        json.dumps(
            dict(
                scope="local numerical spectrum dependency/quality; no production publication",
                status="passed",
                runtime_source_hash=source_hash(),
                records=records,
                expected_frequencies_hz=expected_frequencies,
                covariance_expected=rho.tolist(),
                covariance_max_absolute_errors=errors,
                vendor_modules_imported=imported_vendor_modules(),
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
