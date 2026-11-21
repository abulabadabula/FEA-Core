"""Analytical expectations and hostile output for R11's independent modal gate."""

import math
from uuid import UUID

import numpy as np
import pytest
from pydantic import ValidationError

from fea_backend.domain.advanced3d import AdvancedRequest, MassDefinition, ModalSettings
from fea_backend.domain.mesh_binding import FrozenMeshBinding, MeshElementBinding
from fea_backend.domain.modal import (
    FrozenModalInput,
    ModalInput,
    ModalQualityReport,
    ModalRawResult,
)
from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal import verify_modal_result
from fea_backend.postprocessing.modal_inputs import contract_hash, freeze_modal_inputs
from fea_backend.postprocessing.modal_reference import modal_reference
from fea_backend.solvers.native.advanced3d.api import run
from fea_backend.solvers.native.advanced3d.common import dependency
from fea_backend.solvers.native.advanced3d.modal import solve_modal
from fea_backend.solvers.native.connected3d.building_benchmarks import benchmark
from fea_backend.solvers.native.connected3d.verification import POLICY, floor_benchmark
from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled


def fixture(doc=None, mass=None, modes=3):
    model = compiled(doc or benchmark_model(), POLICY)
    request = ModalInput(
        case_id="modal:1",
        mass=mass or MassDefinition(nodal=({"node_id": "node:j", "mass_kg": 1000},)),
        settings=ModalSettings(modes=modes),
    )
    frozen = freeze_modal_inputs(model, request)
    result = solve_modal(model, request.mass, request.settings).result
    return model, frozen, ModalRawResult(input_hash=contract_hash(frozen), result=result)


def assert_passed(model, frozen, raw):
    report = verify_modal_result(model, frozen, raw)
    assert report.status == "passed", [m.model_dump() for m in report.metrics if m.error > m.limit]
    assert report.input_hash == raw.input_hash
    assert report.raw_hash == contract_hash(raw)
    assert report.shape_is_physical_displacement is False
    assert ModalQualityReport.model_validate_json(report.model_dump_json()) == report
    return report


def test_tip_mass_analytical_frequencies_and_massless_rotations():
    model, frozen, raw = fixture()
    assert_passed(model, frozen, raw)
    expected = np.sqrt(
        np.array([3 * 200e9 * 4e-6 / 27, 3 * 200e9 * 8e-6 / 27, 200e9 * 0.01 / 3]) / 1000
    ) / (2 * np.pi)
    assert [m.frequency_hz for m in raw.result.modes] == pytest.approx(expected, rel=1e-10)
    assert frozen.reduced_dofs == 6
    assert raw.result.resolved_finite_modes == 3
    assert FrozenModalInput.model_validate_json(frozen.model_dump_json()) == frozen


def test_sdof_cantilever_and_supported_mass_is_not_accessible():
    doc = benchmark_model()
    doc["supports"].append(dict(node_id="node:j", fixed_dofs=["UX", "UZ", "RX", "RY"]))
    mass = MassDefinition(
        nodal=({"node_id": "node:j", "mass_kg": 1000}, {"node_id": "node:i", "mass_kg": 400})
    )
    model, frozen, raw = fixture(doc, mass, modes=1)
    assert_passed(model, frozen, raw)
    expected = math.sqrt(3 * 200e9 * 8e-6 / 3**3 / 1000) / (2 * math.pi)
    assert raw.result.modes[0].frequency_hz == pytest.approx(expected, rel=1e-10)
    x, y, z = raw.result.direction_mass
    assert y.represented_mass_kg == pytest.approx(1400)
    assert y.accessible_mass_kg == pytest.approx(1000)
    assert y.captured_mass_kg == pytest.approx(1000)
    assert y.accessible_ratio == pytest.approx(1)
    assert x.accessible_ratio is None and z.accessible_ratio is None


def test_independent_two_dof_axial_chain_eigenproblem():
    doc = benchmark_model()
    doc["nodes"] = [dict(id=f"n{i}", coordinates=[1.5 * i, 0, 0]) for i in range(3)]
    doc["elements"] = [
        dict(id=f"e{i}", kind="frame3d", node_ids=[f"n{i}", f"n{i + 1}"], section_id="sec:1")
        for i in range(2)
    ]
    doc["supports"][0]["node_id"] = "n0"
    doc["supports"].extend(
        dict(node_id=f"n{i}", fixed_dofs=["UY", "UZ", "RX", "RY", "RZ"]) for i in (1, 2)
    )
    doc["loads"][0]["target_id"] = "n2"
    mass = MassDefinition(nodal=tuple(dict(node_id=f"n{i}", mass_kg=1000) for i in (1, 2)))
    model, frozen, raw = fixture(doc, mass, modes=2)
    assert_passed(model, frozen, raw)
    expected = (200e9 * 0.01 / 1.5 / 1000) * np.array(
        [(3 - math.sqrt(5)) / 2, (3 + math.sqrt(5)) / 2]
    )
    assert [m.eigenvalue_rad2_s2 for m in raw.result.modes] == pytest.approx(expected, rel=1e-10)


@pytest.mark.parametrize("kind", ["eccentric_floor", "rigid_ends", "beam_shell"])
def test_mass_integration_and_same_constraint_transform(kind):
    if kind == "eccentric_floor":
        doc = floor_benchmark()
        mass = MassDefinition(
            nodal=tuple(dict(node_id=f"t{i}", mass_kg=100 * (i + 1)) for i in range(3))
        )
        count = 6
    else:
        doc = benchmark("frame-wall") if kind == "beam_shell" else benchmark_model()
        if kind == "rigid_ends":
            doc["elements"][0]["end_geometry"] = dict(
                rigid_length_i=0.4, rigid_length_j=0.3, offset_i=[0, 0.2, 0], offset_j=[0, 0.2, 0]
            )
        # A zero-radius straight rigid line has no inertia about its own axis.
        # Five finite modes are physical; requesting a sixth must remain rejected.
        mass, count = MassDefinition(element_self_mass=True), 12 if kind == "beam_shell" else 5
    model, frozen, raw = fixture(doc, mass, modes=count)
    assert_passed(model, frozen, raw)
    expected = (
        600
        if kind == "eccentric_floor"
        else (2500 * (108 * 0.09 + 36 * 0.2) if kind == "beam_shell" else 235.5)
    )
    assert sum(c.mass_kg for c in frozen.mass_contributions) == pytest.approx(expected, rel=1e-12)


@pytest.mark.parametrize(
    "field,value,metric",
    [
        ("frequency_hz", 1.0, "frequency"),
        ("period_s", 1.0, "period"),
        ("eigenvalue_rad2_s2", 1.0, "eigen_residual"),
        ("modal_mass_kg", 1.0, "modal_mass"),
        ("participation_xyz", (1.0, 1.0, 1.0), "participation"),
        ("effective_mass_xyz_kg", (1.0, 1.0, 1.0), "effective_mass"),
        ("residual_relative", 0.2, "reported_residual"),
    ],
)
def test_recomputes_all_modal_scalars(field, value, metric):
    model, frozen, raw = fixture()
    modes = (raw.result.modes[0].model_copy(update={field: value}), *raw.result.modes[1:])
    raw = raw.model_copy(update={"result": raw.result.model_copy(update={"modes": modes})})
    report = verify_modal_result(model, frozen, raw)
    assert report.status == "failed"
    assert any(m.name == metric and m.error > m.limit for m in report.metrics)


@pytest.mark.parametrize(
    "kind", ["fixed_dof", "scale", "sign", "massless_rotation", "duplicate_mode"]
)
def test_corrupt_shapes_fail_even_with_forged_green_metrics(kind):
    model, frozen, raw = fixture()
    mode = raw.result.modes[0]
    shape = np.array(mode.shape)
    if kind == "fixed_dof":
        shape[0] = 0.1
    elif kind == "scale":
        shape *= 2
    elif kind == "sign":
        shape *= -1
    elif kind == "massless_rotation":
        index = next(
            e.index for e in model.dof_map.entries if e.node_id == "node:j" and e.dof == "RY"
        )
        shape[index] += 0.2
    else:
        shape = np.array(raw.result.modes[1].shape)
    mode = mode.model_copy(update={"shape": tuple(shape), "residual_relative": 0.0})
    raw = raw.model_copy(
        update={
            "result": raw.result.model_copy(
                update={"modes": (mode, *raw.result.modes[1:]), "orthogonality_error": 0.0}
            )
        }
    )
    assert verify_modal_result(model, frozen, raw).status == "failed"


@pytest.mark.parametrize(
    "field,value,metric",
    [
        ("represented_mass_kg", 2000.0, "represented_mass"),
        ("accessible_mass_kg", 2000.0, "accessible_mass"),
        ("captured_mass_kg", 2000.0, "captured_mass"),
        ("accessible_ratio", 0.5, "UX_mass_ratio"),
    ],
)
def test_recomputes_direction_mass_and_coverage(field, value, metric):
    model, frozen, raw = fixture()
    directions = raw.result.direction_mass
    directions = (directions[0].model_copy(update={field: value}), *directions[1:])
    raw = raw.model_copy(
        update={"result": raw.result.model_copy(update={"direction_mass": directions})}
    )
    report = verify_modal_result(model, frozen, raw)
    assert report.status == "failed"
    assert any(m.name == metric and m.error > m.limit for m in report.metrics)


@pytest.mark.parametrize(
    "kind",
    [
        "revision",
        "stiffness",
        "constraint",
        "mass",
        "case",
        "raw_hash",
        "source",
        "contribution",
        "rank",
        "indices",
        "directions",
        "short_shape",
        "nonfinite",
        "oversize",
    ],
)
def test_rejects_unbound_or_malformed_output(kind):
    model, frozen, raw = fixture()
    if kind == "revision":
        model = model.model_copy(update={"revision_id": UUID(int=99)})
    elif kind == "stiffness":
        material = model.materials[0].model_copy(update={"E": 100e9})
        model = model.model_copy(update={"materials": (material,)})
    elif kind == "constraint":
        frozen = frozen.model_copy(update={"constraint_hash": "sha256:" + "0" * 64})
    elif kind == "mass":
        raw = raw.model_copy(
            update={"result": raw.result.model_copy(update={"mass_hash": "sha256:" + "0" * 64})}
        )
    elif kind == "case":
        frozen = frozen.model_copy(
            update={"analysis": frozen.analysis.model_copy(update={"case_id": "modal:other"})}
        )
    elif kind == "raw_hash":
        raw = raw.model_copy(update={"input_hash": "sha256:" + "0" * 64})
    elif kind == "source":
        raw = raw.model_copy(
            update={
                "result": raw.result.model_copy(
                    update={"runtime_source_hash": "sha256:" + "0" * 64}
                )
            }
        )
    elif kind == "contribution":
        raw = raw.model_copy(
            update={"result": raw.result.model_copy(update={"mass_contributions": ()})}
        )
    elif kind == "rank":
        raw = raw.model_copy(
            update={"result": raw.result.model_copy(update={"resolved_finite_modes": 4})}
        )
    elif kind == "directions":
        raw = raw.model_copy(
            update={
                "result": raw.result.model_copy(
                    update={"direction_mass": raw.result.direction_mass[::-1]}
                )
            }
        )
    else:
        mode = raw.result.modes[0]
        update = {
            "indices": {"index": 2},
            "short_shape": {"shape": (0.0,)},
            "nonfinite": {"shape": (float("nan"),) * len(mode.shape)},
            "oversize": {"shape": (0.0,) * 6001},
        }[kind]
        raw = raw.model_copy(
            update={
                "result": raw.result.model_copy(
                    update={"modes": (mode.model_copy(update=update), *raw.result.modes[1:])}
                )
            }
        )
    with pytest.raises(BackendError):
        verify_modal_result(model, frozen, raw)


def test_valid_repeated_subspace_and_truncation_rejected_independently():
    doc = benchmark_model()
    doc["sections"][0]["Iz"] = 4e-6
    model, frozen, raw = fixture(doc, modes=2)
    assert_passed(model, frozen, raw)
    one = frozen.analysis.model_copy(update={"settings": ModalSettings(modes=1)})
    frozen_one = freeze_modal_inputs(model, one)
    forged = raw.result.model_copy(
        update={
            "settings": one.settings,
            "dependency_hash": dependency(model, one.mass, one.settings),
            "modes": raw.result.modes[:1],
        }
    )
    with pytest.raises(BackendError) as error:
        verify_modal_result(
            model, frozen_one, ModalRawResult(input_hash=contract_hash(frozen_one), result=forged)
        )
    assert error.value.code == "MODAL_QUALITY_REPEATED_GROUP"


def test_complete_repeated_basis_can_rotate_without_changing_coverage():
    doc = benchmark_model()
    doc["sections"][0]["Iz"] = 4e-6
    model, frozen, raw = fixture(doc, modes=2)
    shapes = np.array([m.shape for m in raw.result.modes]).T
    shapes = shapes @ np.array([[0.6, -0.8], [0.8, 0.6]])
    translations = [e.index for e in model.dof_map.entries if e.dof.startswith("U")]
    tip = [
        e.index for e in model.dof_map.entries if e.node_id == "node:j" and e.dof.startswith("U")
    ]
    modes = []
    for i, mode in enumerate(raw.result.modes):
        phi = shapes[:, i]
        phi /= phi[translations[int(np.argmax(np.abs(phi[translations])))]]
        modal_mass = 1000 * float(phi[tip] @ phi[tip])
        gamma = 1000 * phi[tip] / modal_mass
        modes.append(
            mode.model_copy(
                update=dict(
                    shape=tuple(phi),
                    modal_mass_kg=modal_mass,
                    participation_xyz=tuple(gamma),
                    effective_mass_xyz_kg=tuple(gamma**2 * modal_mass),
                )
            )
        )
    rotated = raw.model_copy(
        update={"result": raw.result.model_copy(update={"modes": tuple(modes)})}
    )
    assert_passed(model, frozen, rotated)


def test_cannot_substitute_higher_valid_modes_for_requested_lowest_modes():
    model, frozen, raw = fixture()
    request = frozen.analysis.model_copy(update={"settings": ModalSettings(modes=2)})
    frozen = freeze_modal_inputs(model, request)
    result = raw.result.model_copy(
        update={
            "settings": request.settings,
            "dependency_hash": dependency(model, request.mass, request.settings),
            "modes": tuple(
                m.model_copy(update={"index": i + 1}) for i, m in enumerate(raw.result.modes[1:])
            ),
        }
    )
    report = verify_modal_result(
        model, frozen, ModalRawResult(input_hash=contract_hash(frozen), result=result)
    )
    assert report.status == "failed"
    assert any(m.name == "lowest_eigenvalue" and m.error > m.limit for m in report.metrics)


def test_explicit_mesh_reference_preserves_source_and_compiled_revision_lineage():
    model, frozen, raw = fixture()
    mesh = FrozenMeshBinding(
        artifact_id=UUID(int=77),
        checksum="sha256:" + "1" * 64,
        byte_length=1,
        mesh_hash="sha256:" + "2" * 64,
        cache_key="sha256:" + "3" * 64,
        source_revision_hash="sha256:" + "4" * 64,
        analysis_model_hash=model.revision_hash,
        implementation_hash="sha256:" + "5" * 64,
        generator_version="binding-unit-test/1",
        elements=tuple(
            MeshElementBinding(
                analysis_id=e.analysis_id, input_id=e.source_id, source_id=e.source_id
            )
            for e in model.elements
        ),
    )
    bound = freeze_modal_inputs(model, frozen.analysis, mesh=mesh)
    assert bound.source_revision_hash == mesh.source_revision_hash
    assert bound.compiled_revision_hash == model.revision_hash
    assert contract_hash(bound) != contract_hash(frozen)
    assert bound.geometry.mesh_hash == mesh.mesh_hash
    assert len(bound.geometry.elements) == len(model.elements)
    assert_passed(model, bound, raw.model_copy(update={"input_hash": contract_hash(bound)}))
    with pytest.raises(BackendError) as missing:
        freeze_modal_inputs(model, frozen.analysis, mesh=mesh.model_copy(update={"elements": ()}))
    assert missing.value.code == "MODAL_GEOMETRY_INVALID"
    with pytest.raises(ValidationError):
        freeze_modal_inputs(
            model,
            frozen.analysis,
            mesh=mesh.model_copy(update={"analysis_model_hash": "sha256:" + "0" * 64}),
        )


def test_quality_does_not_call_the_modal_solver(monkeypatch):
    model, frozen, raw = fixture()

    def forbidden(*args, **kwargs):
        raise AssertionError("The independent gate must not rerun solve_modal")

    monkeypatch.setattr("fea_backend.solvers.native.advanced3d.modal.solve_modal", forbidden)
    assert_passed(model, frozen, raw)


def test_source_change_at_quality_exit_is_rejected(monkeypatch):
    model, frozen, raw = fixture()
    monkeypatch.setattr(
        "fea_backend.postprocessing.modal.source_hash", lambda: "sha256:" + "0" * 64
    )
    with pytest.raises(BackendError) as error:
        verify_modal_result(model, frozen, raw)
    assert error.value.code == "MODAL_QUALITY_SOURCE_CHANGED"


def test_existing_local_api_requires_independent_quality_before_return(monkeypatch):
    model, frozen, raw = fixture()
    request = AdvancedRequest(mass=frozen.analysis.mass, modal=frozen.analysis.settings)
    original = solve_modal

    def corrupt(*args, **kwargs):
        state = original(*args, **kwargs)
        mode = state.result.modes[0].model_copy(update={"frequency_hz": 1.0})
        from dataclasses import replace

        return replace(
            state, result=state.result.model_copy(update={"modes": (mode, *state.result.modes[1:])})
        )

    monkeypatch.setattr("fea_backend.solvers.native.advanced3d.api.solve_modal", corrupt)
    with pytest.raises(BackendError) as error:
        run(model, request)
    assert error.value.code == "MODAL_QUALITY_FAILED"


def test_reference_singular_mass_exact_small_system():
    # K=[[4,-2],[-2,3]], M=diag(5,0): elastic equilibrium gives q2=2*q1/3.
    # The single finite eigenvalue is (4 - 4/3)/5 = 8/15.
    K, M = np.array([[4.0, -2], [-2, 3]]), np.diag([5.0, 0])
    reference = modal_reference(K, M, np.array([[5.0, 0, 0], [0, 0, 0]]))
    assert reference.eigenvalues == pytest.approx([8 / 15], rel=1e-12)
    assert reference.accessible_mass == pytest.approx([5, 0, 0], rel=1e-12)


@pytest.mark.parametrize(
    "K,M",
    [
        (np.array([[1.0, 1], [1, 1]]), np.eye(2)),
        (np.eye(2), np.array([[1.0, 2], [2, 1]])),
        (np.eye(2), np.array([[0.0, 1], [1, 1]])),
        (np.array([[1.0, 1], [0, 1]]), np.eye(2)),
    ],
)
def test_reference_rejects_mechanism_negative_or_asymmetric_matrices(K, M):
    with pytest.raises(BackendError):
        modal_reference(K, M, np.zeros((2, 3)))


def test_cancellation_before_freeze_and_during_verification():
    model, frozen, raw = fixture()
    with pytest.raises(BackendError) as error:
        freeze_modal_inputs(model, frozen.analysis, cancelled=lambda: True)
    assert error.value.code == "ANALYSIS_CANCELLED"
    calls = 0

    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 5

    with pytest.raises(BackendError) as error:
        verify_modal_result(model, frozen, raw, cancelled=cancelled)
    assert error.value.code == "ANALYSIS_CANCELLED"
    assert calls == 5


def test_report_cannot_claim_pass_when_metrics_fail():
    model, frozen, raw = fixture()
    report = assert_passed(model, frozen, raw)
    data = report.model_dump(mode="json")
    data["metrics"][0]["error"] = 1.0
    with pytest.raises(ValidationError):
        ModalQualityReport.model_validate(data)


def test_frozen_budgets_and_mesh_revision_cannot_be_bypassed():
    model, frozen, _ = fixture()
    with pytest.raises(ValidationError):
        FrozenModalInput.model_validate(frozen.model_dump() | {"reduced_dofs": 1201})
    with pytest.raises(ValidationError):
        FrozenModalInput.model_validate(
            frozen.model_dump() | {"source_revision_hash": "sha256:" + "0" * 64}
        )
    request = frozen.analysis.model_copy(
        update={"settings": ModalSettings(modes=1, max_reduced_dofs=1)}
    )
    with pytest.raises(BackendError) as error:
        freeze_modal_inputs(model, request)
    assert error.value.code == "ADVANCED_RESOURCE_LIMIT"
