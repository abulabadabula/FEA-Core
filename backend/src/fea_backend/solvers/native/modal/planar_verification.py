"""Local analytical planar qualification; never run in a hosted attempt/startup."""

import math
from typing import Any

import numpy as np

from fea_backend.domain.advanced3d import MassDefinition, ModalSettings
from fea_backend.domain.compilation import CompileSettings
from fea_backend.domain.modal import ModalInput, ModalRawResult
from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal import verify_modal_result
from fea_backend.postprocessing.modal_inputs import contract_hash, freeze_modal_inputs
from fea_backend.solvers.base import SolverAdapter
from fea_backend.solvers.native.advanced3d.modal import solve_modal
from fea_backend.solvers.native.frame3d.verification import compiled
from fea_backend.solvers.native.verification import benchmark_model


def verify_planar(adapter: SolverAdapter) -> list[dict[str, Any]]:
    observations = []
    for name, mass in (
        ("planar-tip", MassDefinition(nodal=({"node_id": "node:j", "mass_kg": 1000},))),
        ("planar-self-mass", MassDefinition(element_self_mass=True)),
        (
            "planar-load-mass",
            MassDefinition(
                load_patterns=({"pattern_id": "pattern:1", "factor": 1},),
                projection=(0, -1, 0),
                gravity_m_s2=10,
            ),
        ),
    ):
        model = compiled(benchmark_model(), CompileSettings())
        if adapter.validate(model, ()):
            raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Planar modal model rejected")
        frozen = freeze_modal_inputs(
            model, ModalInput(case_id="modal:planar", mass=mass, settings=ModalSettings(modes=2))
        )
        result = solve_modal(model, mass, frozen.analysis.settings).result
        tip_mass = (
            1000
            if name == "planar-tip"
            else 7850 * 0.01 * 3 / 2
            if name == "planar-self-mass"
            else 100
        )
        expected = [
            math.sqrt(k / tip_mass) / (2 * math.pi)
            for k in (3 * 200e9 * 8.33e-6 / 27, 200e9 * 0.01 / 3)
        ]
        report = verify_modal_result(
            model, frozen, ModalRawResult(input_hash=contract_hash(frozen), result=result)
        )
        if report.status != "passed" or not np.allclose(
            [m.frequency_hz for m in result.modes], expected, rtol=1e-10, atol=1e-12
        ):
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "Planar modal analytic check failed"
            )
        if any(e.dof not in {"UX", "UY", "RZ"} for e in model.dof_map.entries):
            raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Planar DOFs changed")
        observations.append(dict(name=name, modes=2, quality="passed", frequencies=expected))
    from fea_backend.solvers.native.plane_verification import benchmark_model as area_model

    for topology in ("q4", "cst"):
        for behavior in ("plane-stress", "plane-strain"):
            source = area_model(topology, behavior)
            source["loads"] = []
            model = compiled(source, CompileSettings())
            mass = MassDefinition(element_self_mass=True)
            frozen = freeze_modal_inputs(
                model,
                ModalInput(case_id="modal:planar-area", mass=mass, settings=ModalSettings(modes=5)),
            )
            result = solve_modal(model, mass, frozen.analysis.settings).result
            report = verify_modal_result(
                model, frozen, ModalRawResult(input_hash=contract_hash(frozen), result=result)
            )
            if (
                adapter.validate(model, ())
                or report.status != "passed"
                or not math.isclose(sum(c.mass_kg for c in result.mass_contributions), 100)
            ):
                raise BackendError(
                    "CAPABILITY_VERIFICATION_FAILED", "Planar area qualification failed"
                )
            observations.append(
                dict(name=f"planar-{topology}-{behavior}", modes=5, quality="passed", mass=100)
            )
    source = benchmark_model()
    source["sections"][0].update(kind="truss2d")
    source["sections"][0].pop("Iz")
    source["elements"][0]["kind"] = "truss2d"
    source["supports"][0]["fixed_dofs"] = ["UX", "UY"]
    source["supports"].append(dict(node_id="node:j", fixed_dofs=["UY"]))
    model = compiled(source, CompileSettings())
    mass = MassDefinition(nodal=({"node_id": "node:j", "mass_kg": 1000},))
    frozen = freeze_modal_inputs(
        model, ModalInput(case_id="modal:planar-truss", mass=mass, settings=ModalSettings(modes=1))
    )
    result = solve_modal(model, mass, frozen.analysis.settings).result
    report = verify_modal_result(
        model, frozen, ModalRawResult(input_hash=contract_hash(frozen), result=result)
    )
    expected_frequency = math.sqrt(200e9 * 0.01 / 3 / 1000) / (2 * math.pi)
    if (
        adapter.validate(model, ())
        or report.status != "passed"
        or not math.isclose(result.modes[0].frequency_hz, expected_frequency, rel_tol=1e-10)
    ):
        raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Planar truss qualification failed")
    observations.append(
        dict(name="planar-truss", modes=1, quality="passed", frequency=expected_frequency)
    )
    return observations
