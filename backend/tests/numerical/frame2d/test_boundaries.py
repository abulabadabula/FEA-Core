"""Boundary corruption, unsupported requests, and numerical fault containment."""

from uuid import UUID

import numpy as np
import pytest

from fea_backend.domain.compilation import CompileRequest, CompileSettings, PrescribedDisplacement
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native import kernel


def compile_input(value, *, settings=None):
    model = CanonicalModel.model_validate(value)
    compiled = compile_model(
        model,
        CompileRequest(
            revision_id=UUID("00000000-0000-0000-0000-000000000009"),
            revision_hash=content_hash(model),
            settings=CompileSettings() if settings is None else settings,
        ),
    )
    assert compiled.model is not None, compiled.report.issues
    return compiled.model


@pytest.fixture
def compiled(cantilever):
    return compile_input(cantilever)


def assert_code(code, operation):
    with pytest.raises(BackendError) as error:
        operation()
    assert error.value.code == code


def test_default_all_cases_rejects_envelope_instead_of_silently_omitting_it(cantilever):
    cantilever["load_combinations"] = [
        {
            "id": "combo:envelope",
            "kind": "envelope",
            "cases": [{"case_id": "case:1", "factor": 1.0}],
        }
    ]
    model = compile_input(cantilever)
    assert_code("UNSUPPORTED_FEATURE", lambda: kernel.solve(model))
    assert_code("UNSUPPORTED_FEATURE", lambda: kernel.solve(model, ("combo:envelope",)))
    # An explicit static-only selection has a distinct, valid request scope.
    assert kernel.solve(model, ("case:1",)).cases == ("case:1",)


def test_linear_add_must_not_silently_rescale_nonzero_prescribed_displacements(cantilever):
    cantilever["load_combinations"] = [
        {
            "id": "combo:double",
            "kind": "linear_add",
            "cases": [{"case_id": "case:1", "factor": 2.0}],
        }
    ]
    model = compile_input(
        cantilever,
        settings=CompileSettings(
            prescribed_displacements=(
                PrescribedDisplacement(node_id="node:1", dof="UY", value=-0.002),
            )
        ),
    )
    assert_code("UNSUPPORTED_FEATURE", lambda: kernel.solve(model, ("combo:double",)))
    actual = kernel.solve(model, ("case:1",))
    root_uy = model.dofs.index(("node:1", "UY"))
    assert actual.displacements[root_uy, 0] == -0.002


@pytest.mark.parametrize(
    "corruption",
    [
        "empty_nodes",
        "negative_node_index",
        "large_node_index",
        "duplicate_node_index",
        "negative_dof_index",
        "large_dof_index",
        "duplicate_dof_index",
        "wrong_dof_order",
    ],
)
def test_malformed_compiled_connectivity_has_stable_input_error(compiled, corruption):
    element = compiled.elements[0]
    if corruption == "empty_nodes":
        malformed = compiled.model_copy(update={"nodes": ()})
    else:
        updates = {
            "negative_node_index": {"node_indices": (-1, 1)},
            "large_node_index": {"node_indices": (0, 999)},
            "duplicate_node_index": {"node_indices": (0, 0)},
            "negative_dof_index": {"dof_indices": (-1, 1, 2, 3, 4, 5)},
            "large_dof_index": {"dof_indices": (0, 1, 2, 3, 4, 999)},
            "duplicate_dof_index": {"dof_indices": (0, 1, 2, 3, 4, 4)},
            "wrong_dof_order": {"dof_indices": (1, 0, 2, 3, 4, 5)},
        }
        malformed = compiled.model_copy(
            update={
                "elements": (element.model_copy(update=updates[corruption]),),
            }
        )
    assert_code("INPUT_INVALID", lambda: kernel.solve(malformed))


@pytest.mark.parametrize("case_index", [False, True, 0.0, 0.5, "0", None])
def test_member_sampling_rejects_noninteger_and_boolean_case_index(compiled, case_index):
    actual = kernel.solve(compiled)
    response = actual.elements["frame:1"]
    assert_code("INPUT_INVALID", lambda: kernel.sample_element(response, case_index, (0.5,)))


def test_small_intentional_transverse_truss_load_is_not_dropped_beside_large_axial_load(cantilever):
    cantilever["elements"][0]["kind"] = "truss2d"
    cantilever["elements"][0]["formulation"] = "linear_axial"
    cantilever["sections"][0] = {
        "id": "sec:1",
        "kind": "truss2d",
        "material_id": "mat:steel",
        "A": 0.01,
    }
    cantilever["supports"] = [
        {"node_id": "node:1", "fixed_dofs": ["UX", "UY"]},
        {"node_id": "node:2", "fixed_dofs": ["UY"]},
    ]
    cantilever["loads"] = [
        {
            "id": "load:udl",
            "kind": "uniform_frame",
            "pattern_id": "pattern:1",
            "target_id": "frame:1",
            "coordinate_system": "local",
            "value": [1e12, 0.1, 0.0],
        }
    ]
    model = compile_input(cantilever)
    assert_code("UNSUPPORTED_FEATURE", lambda: kernel.solve(model))


def test_nonfinite_sparse_solver_output_is_rejected_before_a_solution_can_escape(
    compiled, monkeypatch
):
    original = kernel.splu
    injected = []

    class CorruptRhsSolve:
        def __init__(self, delegate):
            self.delegate = delegate
            self.U = delegate.U

        def solve(self, rhs, trans="N"):
            actual = self.delegate.solve(rhs, trans=trans)
            if rhs.ndim == 2:
                injected.append(True)
                return np.full_like(actual, np.nan)
            return actual

    def corrupt_factorization(*args, **kwargs):
        return CorruptRhsSolve(original(*args, **kwargs))

    monkeypatch.setattr(kernel, "splu", corrupt_factorization)
    assert_code("NONFINITE_RESULT", lambda: kernel.solve(compiled))
    assert injected, "The fault must affect the actual displacement RHS solve"


def test_full_original_stiffness_and_load_are_retained_for_reaction_recovery(compiled):
    actual = kernel.solve(compiled)
    root_ux = compiled.dofs.index(("node:1", "UX"))
    root_uy = compiled.dofs.index(("node:1", "UY"))
    tip_uy = compiled.dofs.index(("node:2", "UY"))
    assert actual.stiffness.format == "csr"
    assert actual.stiffness.shape == (6, 6)
    assert actual.stiffness[root_ux, root_ux] == pytest.approx(200e9 * 0.01 / 3.0)
    assert actual.stiffness[root_uy, tip_uy] == pytest.approx(-12 * 200e9 * 8.33e-6 / 3.0**3)
    assert actual.loads[root_uy, 0] == 0.0
    assert actual.loads[tip_uy, 0] == -1000.0
    assert actual.reactions[root_uy, 0] == pytest.approx(1000.0)


def test_two_rhs_use_one_actual_sparse_factorization(cantilever, monkeypatch):
    cantilever["load_cases"].append(
        {
            "id": "case:double",
            "kind": "linear_static",
            "patterns": [{"pattern_id": "pattern:1", "factor": 2.0}],
        }
    )
    model = compile_input(cantilever)
    original = kernel.splu
    calls = []

    def count_factorization(*args, **kwargs):
        calls.append(True)
        return original(*args, **kwargs)

    monkeypatch.setattr(kernel, "splu", count_factorization)
    actual = kernel.solve(model)
    assert len(calls) == actual.factorizations == 1
    first, second = actual.cases.index("case:1"), actual.cases.index("case:double")
    np.testing.assert_allclose(
        actual.displacements[:, second], 2 * actual.displacements[:, first], rtol=2e-11, atol=1e-13
    )


@pytest.mark.parametrize("change", ["rigidity", "length", "boundary"])
def test_factorization_key_changes_with_the_reduced_physical_system(cantilever, change):
    before = kernel.solve(compile_input(cantilever))
    if change == "rigidity":
        cantilever["materials"][0]["E"] *= 2
    elif change == "length":
        cantilever["nodes"][1]["coordinates"][0] *= 2
    else:
        cantilever["supports"].append({"node_id": "node:2", "fixed_dofs": ["RZ"]})
    after = kernel.solve(compile_input(cantilever))
    assert before.factorization_key != after.factorization_key


def test_load_changes_keep_a_factorization_key_but_never_a_stale_solution(cantilever):
    before = kernel.solve(compile_input(cantilever))
    cantilever["loads"][0]["force"][1] *= 2
    after = kernel.solve(compile_input(cantilever))
    assert before.factorization_key == after.factorization_key
    np.testing.assert_allclose(
        after.displacements, 2 * before.displacements, rtol=2e-11, atol=1e-13
    )
