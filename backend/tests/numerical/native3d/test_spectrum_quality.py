"""R14 independent spectrum checks and hostile dependency/output boundaries."""

import math
from uuid import UUID

import numpy as np
import pytest
from pydantic import ValidationError
from scipy.linalg import solve_continuous_lyapunov

from fea_backend.domain.advanced3d import (
    AdvancedRequest,
    MassDefinition,
    ModalSettings,
    SpectrumResult,
    SpectrumSettings,
)
from fea_backend.domain.contracts import ResultField
from fea_backend.domain.mesh_binding import FrozenMeshBinding, MeshElementBinding
from fea_backend.domain.modal import ModalInput, ModalRawResult
from fea_backend.domain.spectrum import (
    FrozenSpectrumInput,
    SpectrumRawResult,
    VerifiedSpectrumResult,
)
from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal_inputs import contract_hash, freeze_modal_inputs
from fea_backend.postprocessing.spectrum import freeze_spectrum_inputs, verify_spectrum_result
from fea_backend.postprocessing.spectrum_reference import (
    reference_accelerations,
    reference_correlation,
)
from fea_backend.solvers.native.advanced3d.api import run
from fea_backend.solvers.native.advanced3d.modal import solve_modal
from fea_backend.solvers.native.advanced3d.spectrum import (
    correlation,
    quadratic_peaks,
    solve_spectrum,
)
from fea_backend.solvers.native.advanced3d.spectrum_api import run_verified_spectrum
from fea_backend.solvers.native.connected3d.building_benchmarks import benchmark
from fea_backend.solvers.native.connected3d.verification import POLICY
from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled


def spectrum(direction="UY", damping=0.05, method="CQC", scale=2.0, **changes):
    values = dict(
        id="EQ:1",
        modal_combination=method,
        direction_combination="SRSS",
        excitations=[
            dict(
                direction=direction,
                scale_m_s2=scale,
                extrapolation="reject",
                function=dict(
                    id="S:1", kind="response_spectrum", damping=damping, points=[[0, 1], [100, 1]]
                ),
            )
        ],
    )
    values.update(changes)
    return SpectrumSettings.model_validate(values)


def dependency(doc=None, mass=None, settings=None):
    model = compiled(doc or benchmark_model(), POLICY)
    mass = mass or MassDefinition(nodal=({"node_id": "node:j", "mass_kg": 1000},))
    settings = settings or ModalSettings(modes=3)
    frozen = freeze_modal_inputs(model, ModalInput(case_id="M:1", mass=mass, settings=settings))
    state = solve_modal(model, mass, settings)
    raw = ModalRawResult(input_hash=contract_hash(frozen), result=state.result)
    return model, frozen, raw, state


def fixture(spectral_settings=None, **kwargs):
    model, modal, modal_raw, state = dependency(**kwargs)
    settings = spectral_settings or spectrum()
    frozen = freeze_spectrum_inputs(model, modal, modal_raw, settings)
    raw = SpectrumRawResult(
        input_hash=contract_hash(frozen),
        modal_raw_hash=contract_hash(modal_raw),
        result=solve_spectrum(model, state, modal.analysis.mass, modal.analysis.settings, settings),
    )
    return model, frozen, modal_raw, raw


def verify(model, frozen, modal_raw, raw):
    report = verify_spectrum_result(model, frozen, modal_raw, raw)
    assert report.status == "passed", [m.model_dump() for m in report.metrics if m.error > m.limit]
    assert report.input_hash == raw.input_hash == contract_hash(frozen)
    assert report.raw_hash == contract_hash(raw)
    assert report.modal_raw_hash == contract_hash(modal_raw)
    assert report.unsigned_scalar_peaks and not report.simultaneous_signed_vector
    return report


def peak(result, field, entity, component):
    return next(
        v
        for c, v in zip(result.channels, result.peaks, strict=True)
        if (c.field, c.entity_id, c.component) == (field, entity, component)
    )


def covariance_reference(omega, damping):
    """Independent full Lyapunov system, unrelated to either closed expression."""
    n = len(omega)
    A, B = np.zeros((2 * n, 2 * n)), np.zeros((2 * n, 1))
    for i, w in enumerate(omega):
        A[2 * i : 2 * i + 2, 2 * i : 2 * i + 2] = [[0, 1], [-w * w, -2 * damping * w]]
        B[2 * i + 1] = 1
    C = solve_continuous_lyapunov(A, -B @ B.T)[::2, ::2]
    assert (
        np.linalg.norm(
            A @ solve_continuous_lyapunov(A, -B @ B.T)
            + solve_continuous_lyapunov(A, -B @ B.T) @ A.T
            + B @ B.T
        )
        < 1e-7
    )
    return C / np.sqrt(np.outer(np.diag(C), np.diag(C)))


@pytest.mark.parametrize("method", ["SRSS", "CQC"])
@pytest.mark.parametrize("scale", [1.0, 2.0, 9.81])
def test_sdof_analytical_peaks_and_scale_exactly_once(method, scale):
    model, frozen, modal_raw, raw = fixture(spectrum(method=method, scale=scale))
    verify(model, frozen, modal_raw, raw)
    assert peak(raw.result, "nodal_displacement", "node:j", "UY") == pytest.approx(
        1000 * scale * 27 / (3 * 200e9 * 8e-6), rel=1e-10
    )
    assert peak(raw.result, "support_resultant", "global-origin", "FY") == pytest.approx(
        1000 * scale
    )
    assert peak(raw.result, "support_resultant", "global-origin", "MZ") == pytest.approx(
        3000 * scale
    )
    assert FrozenSpectrumInput.model_validate_json(frozen.model_dump_json()) == frozen


@pytest.mark.parametrize(
    "omega,zeta",
    [
        ([2, 2.03, 9], 0.05),
        ([1, 1, 3], 0.05),
        ([1, 1 + 1e-10, 3], 0.005),
        ([1, 20, 100], 0.2),
        ([0.5, 1, 4], 0.9),
    ],
)
def test_reference_covariance_matches_independent_lyapunov_system(omega, zeta):
    omega = np.asarray(omega, dtype=float)
    expected = covariance_reference(omega, zeta)
    assert reference_correlation(omega, zeta, "CQC") == pytest.approx(expected, rel=1e-9, abs=1e-12)
    assert correlation(omega, zeta, "CQC") == pytest.approx(expected, rel=1e-9, abs=1e-12)


@pytest.mark.parametrize("zeta", [1e-10, 1e-200, 5e-324])
def test_tiny_positive_damping_and_exact_repeated_roots(zeta):
    omega = np.array([1.0, 1.0, 2.0])
    rho = reference_correlation(omega, zeta, "CQC")
    assert np.isfinite(rho).all()
    assert rho[0, 1] == 1
    assert rho == pytest.approx(correlation(omega, zeta, "CQC"), abs=1e-15)


def test_zero_damping_and_close_root_refusals():
    assert reference_correlation(np.array([1.0, 2.0]), 0, "CQC") == pytest.approx(np.eye(2))
    for method, zeta in [("CQC", 0), ("SRSS", 0.05)]:
        with pytest.raises(BackendError) as error:
            reference_correlation(np.array([1.0, 1.0 + 1e-10]), zeta, method)
        assert error.value.code == "SPECTRUM_REPEATED_ZERO_DAMPING"


def test_independent_interpolation_endpoints_constant_and_range_rejection():
    item = spectrum().excitations[0]
    item = item.model_copy(
        update={
            "function": item.function.model_copy(
                update={"points": ((0.0, 0.0), (1.0, 2.0), (3.0, 1.0))}
            )
        }
    )
    assert reference_accelerations(item, np.array([0, 0.5, 1, 2, 3])) == pytest.approx(
        [0, 2, 4, 3, 2]
    )
    with pytest.raises(BackendError, match="outside"):
        reference_accelerations(item, np.array([3.01]))
    assert reference_accelerations(
        item.model_copy(update={"extrapolation": "constant"}), np.array([-1, 4])
    ) == pytest.approx([0, 2])


@pytest.mark.parametrize("factor", [9.81, 0.5, 0.0])
@pytest.mark.parametrize("target", ["combined", "direction", "acceleration"])
def test_tampered_scale_or_peak_cannot_pass_quality(target, factor):
    model, frozen, modal_raw, raw = fixture()
    result = raw.result
    if target == "combined":
        result = result.model_copy(update={"peaks": tuple(v * factor for v in result.peaks)})
    else:
        row = result.directions[0]
        key = "peaks" if target == "direction" else "spectral_accelerations_m_s2"
        row = row.model_copy(update={key: tuple(v * factor for v in getattr(row, key))})
        result = result.model_copy(update={"directions": (row,)})
    report = verify_spectrum_result(
        model, frozen, modal_raw, raw.model_copy(update={"result": result})
    )
    assert report.status == "failed"
    assert any(m.error > m.limit for m in report.metrics)


@pytest.mark.parametrize("target", ["input", "modal_hash", "settings", "channel", "warnings"])
def test_foreign_identity_or_metadata_is_rejected(target):
    model, frozen, modal_raw, raw = fixture()
    if target == "input":
        raw = raw.model_copy(update={"input_hash": "sha256:" + "f" * 64})
    elif target == "modal_hash":
        raw = raw.model_copy(update={"modal_raw_hash": "sha256:" + "f" * 64})
    elif target == "settings":
        raw = raw.model_copy(
            update={
                "result": raw.result.model_copy(
                    update={
                        "settings": raw.result.settings.model_copy(
                            update={"direction_combination": "ABS"}
                        )
                    }
                )
            }
        )
    elif target == "channel":
        channels = list(raw.result.channels)
        channels[0] = channels[0].model_copy(update={"unit": "N"})
        raw = raw.model_copy(
            update={"result": raw.result.model_copy(update={"channels": tuple(channels)})}
        )
    else:
        raw = raw.model_copy(
            update={"result": raw.result.model_copy(update={"warnings": ("hidden",)})}
        )
    with pytest.raises(BackendError):
        verify_spectrum_result(model, frozen, modal_raw, raw)


@pytest.mark.parametrize("target", ["revision", "mass", "compiler", "implementation", "shape"])
def test_stale_or_modified_modal_dependency_is_rejected(target):
    model, frozen, modal_raw, raw = fixture()
    if target == "revision":
        model = model.model_copy(update={"revision_id": UUID(int=9876)})
    elif target == "compiler":
        model = model.model_copy(update={"compiler_version": "foreign/1"})
    else:
        result = modal_raw.result
        if target == "mass":
            result = result.model_copy(update={"mass_hash": "sha256:" + "f" * 64})
        elif target == "implementation":
            result = result.model_copy(update={"runtime_source_hash": "sha256:" + "f" * 64})
        else:
            mode = result.modes[0]
            shape = tuple(v * 1.1 for v in mode.shape)
            result = result.model_copy(
                update={"modes": (mode.model_copy(update={"shape": shape}), *result.modes[1:])}
            )
        modal_raw = modal_raw.model_copy(update={"result": result})
    with pytest.raises(BackendError):
        verify_spectrum_result(model, frozen, modal_raw, raw)


def test_independently_failing_modal_cannot_be_refrozen_as_success():
    model, modal, modal_raw, _ = dependency()
    mode = modal_raw.result.modes[0]
    bad = mode.model_copy(update={"shape": tuple(v * 1.1 for v in mode.shape)})
    modal_raw = modal_raw.model_copy(
        update={
            "result": modal_raw.result.model_copy(
                update={"modes": (bad, *modal_raw.result.modes[1:])}
            )
        }
    )
    with pytest.raises(BackendError) as error:
        freeze_spectrum_inputs(model, modal, modal_raw, spectrum())
    assert error.value.code == "SPECTRUM_MODAL_QUALITY_FAILED"


@pytest.mark.parametrize(
    "changes",
    [
        {"peaks": (-1.0,)},
        {"peaks": (float("nan"),)},
        {"directions": ()},
        {"simultaneous_signed_vector": True},
        {"analysis": "linear_static"},
    ],
)
def test_statistical_contract_rejects_invalid_shape_or_semantics(changes):
    _, _, _, raw = fixture()
    with pytest.raises(ValidationError):
        SpectrumResult.model_validate({**raw.result.model_dump(), **changes})


def test_subnormal_peaks_do_not_disappear_and_zero_is_exact():
    values = np.array([[1e-310, 0.0], [0.0, 0.0], [3e-310, 4e-310]])
    peaks = quadratic_peaks(values, np.eye(2))
    assert peaks[0] == 1e-310 and peaks[1] == 0
    assert math.isclose(peaks[2], 5e-310, rel_tol=1e-13, abs_tol=0)


@pytest.mark.parametrize("rho", [np.full((2, 2), np.nan), np.zeros((1, 2))])
def test_invalid_quadratic_inputs_fail_closed(rho):
    with pytest.raises(BackendError):
        quadratic_peaks(np.ones((1, 2)), rho)


@pytest.mark.parametrize("phase", ["freeze", "run", "verify", "reference"])
def test_cancellation_prevents_verified_result(phase):
    model, frozen, modal_raw, raw = fixture()
    with pytest.raises(BackendError) as error:
        if phase == "freeze":
            freeze_spectrum_inputs(
                model, frozen.modal, modal_raw, frozen.settings, cancelled=lambda: True
            )
        elif phase == "run":
            run_verified_spectrum(model, frozen, modal_raw, cancelled=lambda: True)
        elif phase == "reference":
            reference_correlation(np.array([1.0, 2.0]), 0.05, "CQC", cancelled=lambda: True)
        else:
            verify_spectrum_result(model, frozen, modal_raw, raw, cancelled=lambda: True)
    assert error.value.code == "ANALYSIS_CANCELLED"


def test_verified_raw_reuse_never_resolves_eigenpairs_again(monkeypatch):
    model, frozen, modal_raw, raw = fixture()

    def forbidden(*args, **kwargs):
        raise AssertionError("Stored dependency must not be replaced by a new modal solve")

    monkeypatch.setattr("fea_backend.solvers.native.advanced3d.modal.solve_modal", forbidden)
    value = run_verified_spectrum(model, frozen, modal_raw)
    assert value.raw == raw
    assert VerifiedSpectrumResult.model_validate_json(value.model_dump_json()) == value
    assert value.quality.modal_quality_hash == contract_hash(value.modal_quality)
    with pytest.raises(ValidationError):
        ResultField.model_validate(value.raw.result.model_dump())


def test_local_api_exports_separate_verified_spectrum_quality():
    model, modal, _, _ = dependency()
    result = run(
        model,
        AdvancedRequest(
            mass=modal.analysis.mass, modal=modal.analysis.settings, spectra=(spectrum(),)
        ),
    )
    assert len(result.spectrum_quality) == len(result.spectra) == 1
    assert result.spectrum_quality[0].status == "passed"
    assert result.spectra[0].simultaneous_signed_vector is False


def axial_dependency():
    doc = benchmark_model()
    doc["nodes"] = [dict(id=f"n{i}", coordinates=[1.5 * i, 0, 0]) for i in range(3)]
    doc["elements"] = [
        dict(id=f"e{i}", kind="frame3d", section_id="sec:1", node_ids=[f"n{i}", f"n{i + 1}"])
        for i in range(2)
    ]
    doc["supports"] = [
        dict(node_id="n0", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"]),
        *[dict(node_id=f"n{i}", fixed_dofs=["UY", "UZ", "RX", "RY", "RZ"]) for i in (1, 2)],
    ]
    doc["loads"][0]["target_id"] = "n2"
    mass = MassDefinition(nodal=tuple(dict(node_id=f"n{i}", mass_kg=1000) for i in (1, 2)))
    return dependency(doc, mass, ModalSettings(modes=1))


def test_mass_coverage_is_an_exact_business_threshold_not_numerical_slack():
    model, modal, modal_raw, _ = axial_dependency()
    ratio = modal_raw.result.direction_mass[0].accessible_ratio
    assert 0 < ratio < 1
    frozen = freeze_spectrum_inputs(
        model, modal, modal_raw, spectrum("UX", minimum_mass_ratio=ratio)
    )
    assert run_verified_spectrum(model, frozen, modal_raw).raw.result.warnings == ()
    above = float(np.nextafter(ratio, 1.0))
    with pytest.raises(BackendError) as error:
        freeze_spectrum_inputs(model, modal, modal_raw, spectrum("UX", minimum_mass_ratio=above))
    assert error.value.code == "SPECTRUM_MASS_COVERAGE"
    warn = freeze_spectrum_inputs(
        model, modal, modal_raw, spectrum("UX", minimum_mass_ratio=above, insufficient_mass="warn")
    )
    assert run_verified_spectrum(model, warn, modal_raw).raw.result.warnings
    with pytest.raises(BackendError) as inaccessible:
        freeze_spectrum_inputs(model, modal, modal_raw, spectrum("UY", insufficient_mass="warn"))
    assert inaccessible.value.code == "SPECTRUM_NO_ACCESSIBLE_MASS"


def test_existing_local_api_rebuilds_poisoned_modal_state_arrays(monkeypatch):
    from dataclasses import replace

    original = solve_modal

    def poison(*args, **kwargs):
        state = original(*args, **kwargs)
        return replace(
            state,
            stiffness=state.stiffness * 0,
            mass=state.mass * 0,
            shapes=np.zeros_like(state.shapes),
        )

    monkeypatch.setattr("fea_backend.solvers.native.advanced3d.api.solve_modal", poison)
    model, modal, _, _ = dependency()
    value = run(
        model,
        AdvancedRequest(
            mass=modal.analysis.mass, modal=modal.analysis.settings, spectra=(spectrum(),)
        ),
    )
    assert peak(value.spectra[0], "support_resultant", "global-origin", "FY") == pytest.approx(2000)
    assert value.spectrum_quality[0].status == "passed"


def test_verifier_does_not_call_production_spectrum_or_correlation(monkeypatch):
    model, frozen, modal_raw, raw = fixture()

    def forbidden(*args, **kwargs):
        raise AssertionError("Independent gate must not use the implementation as expected")

    for name in ("solve_spectrum", "correlation", "quadratic_peaks"):
        monkeypatch.setattr("fea_backend.solvers.native.advanced3d.spectrum." + name, forbidden)
    verify(model, frozen, modal_raw, raw)


def test_verification_failure_never_returns_local_success(monkeypatch):
    model, frozen, modal_raw, raw = fixture()
    bad = raw.result.model_copy(update={"peaks": tuple(v * 2 for v in raw.result.peaks)})
    monkeypatch.setattr(
        "fea_backend.solvers.native.advanced3d.spectrum_api.solve_spectrum",
        lambda *args, **kwargs: bad,
    )
    with pytest.raises(BackendError) as error:
        run_verified_spectrum(model, frozen, modal_raw)
    assert error.value.code == "SPECTRUM_QUALITY_FAILED"


def test_receipt_hashes_cannot_be_relabelled_after_verification():
    model, frozen, modal_raw, _ = fixture()
    value = run_verified_spectrum(model, frozen, modal_raw)
    data = value.model_dump()
    data["raw"]["result"]["peaks"] = tuple(v * 2 for v in value.raw.result.peaks)
    with pytest.raises(ValidationError, match="SPECTRUM_VERIFIED_DEPENDENCY_INVALID"):
        VerifiedSpectrumResult.model_validate(data)


@pytest.mark.parametrize("change", ["ordinate", "double_g", "wrong_function", "point_budget"])
def test_explicit_pseudo_acceleration_units_and_function_limits(change):
    data = spectrum().model_dump()
    excitation = data["excitations"][0]
    if change == "ordinate":
        excitation["ordinate"] = "acceleration_m_s2"
    elif change == "double_g":
        excitation["multiply_g"] = True
    elif change == "wrong_function":
        excitation["function"]["kind"] = "time_history"
    else:
        excitation["function"]["points"] = tuple((i * 0.01, 1.0) for i in range(10_001))
    with pytest.raises(ValidationError):
        SpectrumSettings.model_validate(data)


def test_two_story_drift_formed_before_statistical_combination():
    doc = benchmark_model()
    doc["sections"][0].update(Iy=4e-6, Iz=4e-6)
    doc["nodes"] = [
        dict(id=f"{side}{i}", coordinates=[x, 0, 1.5 * i])
        for side, x in (("n", 0), ("s", 2))
        for i in range(3)
    ]
    doc["elements"] = [
        dict(
            id=f"{side}:e{i}",
            kind="frame3d",
            section_id="sec:1",
            node_ids=[f"{side}{i}", f"{side}{i + 1}"],
        )
        for side in ("n", "s")
        for i in range(2)
    ]
    doc["supports"] = [
        dict(node_id="n0", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"]),
        dict(node_id="s0", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"]),
        *[dict(node_id=f"n{i}", fixed_dofs=["UY", "UZ", "RX", "RZ"]) for i in (1, 2)],
        *[dict(node_id=f"s{i}", fixed_dofs=["UZ", "RX", "RZ"]) for i in (1, 2)],
    ]
    doc["constraints"] = [
        dict(
            id=f"floor{i}",
            kind="Diaphragm",
            node_ids=[f"n{i}", f"s{i}"],
            dofs=["UX", "UY"],
            diaphragm=dict(reference_node_id=f"n{i}"),
        )
        for i in (1, 2)
    ]
    doc["loads"][0]["target_id"] = "n2"
    doc["building"] = dict(
        id="B",
        base_elevation=0,
        stories=[
            dict(
                id=f"story{i}",
                elevation=1.5 * i,
                reference_node_id=f"n{i}",
                diaphragm_id=f"floor{i}",
                drift_pairs=[dict(id=f"pair{i}", top_node_id=f"n{i}", bottom_node_id=f"n{i - 1}")],
            )
            for i in (1, 2)
        ],
    )
    mass = MassDefinition(
        nodal=tuple(dict(node_id=f"{side}{i}", mass_kg=500) for side in ("n", "s") for i in (1, 2))
    )
    spec = spectrum("UX").model_dump()
    # Two explicit plateaus excite the higher mode enough to make subtracting
    # independently combined nodal peaks a strong, observable counterexample.
    spec["excitations"][0]["function"]["points"] = [
        (0.0, 100.0),
        (0.1, 100.0),
        (0.2, 1.0),
        (100.0, 1.0),
    ]
    model, frozen, modal_raw, raw = fixture(
        SpectrumSettings.model_validate(spec), doc=doc, mass=mass, settings=ModalSettings(modes=2)
    )
    verify(model, frozen, modal_raw, raw)
    # Exact cantilever point flexibility, with independent 2x2 eigenvectors.
    flexibility = 1.5**3 / (6 * 2 * 200e9 * 4e-6) * np.array([[2.0, 5.0], [5.0, 16.0]])
    compliance, phi = np.linalg.eigh(flexibility)
    lam = 1 / (1000 * compliance)
    periods = 2 * np.pi / np.sqrt(lam)
    assert min(periods) < 0.1 and max(periods) > 0.2
    accelerations = np.where(periods < 0.1, 200.0, 2.0)
    signed = phi * (phi.T @ np.ones(2) * accelerations / lam)[None, :]
    rho = covariance_reference(np.sqrt(lam), 0.05)
    drift = signed[1] - signed[0]
    expected = math.sqrt(float(drift @ rho @ drift))
    value = peak(raw.result, "story_monitor_drift", "story2", "pair2:UX")
    assert value == pytest.approx(expected, rel=1e-9)
    assert peak(raw.result, "story_monitor_drift_ratio", "story2", "pair2:UX") == pytest.approx(
        expected / 1.5
    )
    wrong = peak(raw.result, "nodal_displacement", "n2", "UX") - peak(
        raw.result, "nodal_displacement", "n1", "UX"
    )
    assert abs(wrong / value - 1) > 0.01


def test_support_resultant_is_combined_after_signed_modal_sum():
    doc = benchmark_model()
    doc["sections"][0].update(Iy=4e-6, Iz=4e-6)
    doc["nodes"] = [
        dict(id=f"{side}{i}", coordinates=[x, 0, 3 * i])
        for side, x in (("a", 0), ("b", 2))
        for i in (0, 1)
    ]
    doc["elements"] = [
        dict(id=side, kind="frame3d", section_id="sec:1", node_ids=[side + "0", side + "1"])
        for side in ("a", "b")
    ]
    doc["supports"] = [
        dict(node_id=side + "0", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"])
        for side in ("a", "b")
    ]
    doc["supports"].extend(
        dict(node_id=side + "1", fixed_dofs=["UY", "UZ", "RX", "RZ"]) for side in ("a", "b")
    )
    doc["loads"][0]["target_id"] = "a1"
    mass = MassDefinition(
        nodal=({"node_id": "a1", "mass_kg": 1000}, {"node_id": "b1", "mass_kg": 1600})
    )
    model, frozen, modal_raw, raw = fixture(
        spectrum("UX"), doc=doc, mass=mass, settings=ModalSettings(modes=2)
    )
    verify(model, frozen, modal_raw, raw)
    omega = np.sqrt(3 * 200e9 * 4e-6 / 27 / np.array([1000, 1600]))
    rho = covariance_reference(omega, 0.05)
    forces = np.array([2000.0, 3200.0])
    expected = math.sqrt(float(forces @ rho @ forces))
    actual = peak(raw.result, "support_resultant", "global-origin", "FX")
    assert actual == pytest.approx(expected, rel=1e-9)
    wrong = sum(peak(raw.result, "support_action", side + "0", "UX") for side in ("a", "b"))
    assert wrong > actual * 1.1


def test_mesh_selection_is_part_of_the_frozen_modal_raw_binding():
    model, modal, modal_raw, _ = dependency()
    mesh = FrozenMeshBinding(
        artifact_id=UUID(int=77),
        checksum="sha256:" + "4" * 64,
        byte_length=1,
        cache_key="sha256:" + "5" * 64,
        mesh_hash="sha256:" + "1" * 64,
        source_revision_hash=model.revision_hash,
        analysis_model_hash=model.revision_hash,
        implementation_hash="sha256:" + "2" * 64,
        generator_version="binding-test/1",
        elements=tuple(
            MeshElementBinding(
                analysis_id=e.analysis_id, input_id=e.source_id, source_id=e.source_id
            )
            for e in model.elements
        ),
    )
    bound = freeze_modal_inputs(model, modal.analysis, mesh=mesh)
    bound_raw = modal_raw.model_copy(update={"input_hash": contract_hash(bound)})
    frozen = freeze_spectrum_inputs(model, bound, bound_raw, spectrum())
    assert run_verified_spectrum(model, frozen, bound_raw).quality.status == "passed"
    changed = freeze_modal_inputs(
        model, modal.analysis, mesh=mesh.model_copy(update={"mesh_hash": "sha256:" + "3" * 64})
    )
    with pytest.raises(BackendError):
        freeze_spectrum_inputs(model, changed, bound_raw, spectrum())


@pytest.mark.parametrize("combination", ["SRSS", "ABS"])
def test_verified_multidirection_combination_and_metadata(combination):
    first, second = spectrum("UY"), spectrum("UZ")
    settings = first.model_copy(
        update={
            "direction_combination": combination,
            "excitations": first.excitations + second.excitations,
        }
    )
    model, frozen, modal_raw, raw = fixture(settings)
    verify(model, frozen, modal_raw, raw)
    a, b = (np.asarray(d.peaks) for d in raw.result.directions)
    expected = np.hypot(a, b) if combination == "SRSS" else a + b
    assert raw.result.peaks == pytest.approx(expected)


def test_verified_complete_repeated_modal_group():
    doc = benchmark_model()
    doc["sections"][0]["Iz"] = 4e-6
    model, frozen, modal_raw, raw = fixture(spectrum(), doc=doc, settings=ModalSettings(modes=2))
    verify(model, frozen, modal_raw, raw)
    assert peak(raw.result, "nodal_displacement", "node:j", "UY") == pytest.approx(
        2000 * 27 / (3 * 200e9 * 4e-6), rel=1e-9
    )


def test_verified_beam_shell_building_response_recovery():
    model, frozen, modal_raw, raw = fixture(
        spectrum("UX", insufficient_mass="warn"),
        doc=benchmark("frame-wall"),
        mass=MassDefinition(element_self_mass=True),
        settings=ModalSettings(modes=12),
    )
    verify(model, frozen, modal_raw, raw)
    assert any(c.field == "surface_bending" and c.analysis_entity_id for c in raw.result.channels)
    assert any(c.field == "story_monitor_drift" for c in raw.result.channels)
