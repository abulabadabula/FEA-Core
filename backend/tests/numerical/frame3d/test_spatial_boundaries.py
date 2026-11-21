"""Spatial engine rejection and fault boundaries."""

import numpy as np
import pytest
from pydantic import ValidationError

from fea_backend.domain.compilation import CompileSettings, PrescribedDisplacement
from fea_backend.domain.models import CanonicalModel
from fea_backend.errors import BackendError
from fea_backend.solvers.pynite_adapter.adapter import PyniteAdapter
from fea_backend.solvers.pynite_adapter.engine import solve
from fea_backend.solvers.pynite_adapter.verification import benchmark_model
from tests.numerical.frame3d.helpers import compiled


@pytest.mark.parametrize("zero_load", [False, True])
def test_release_mechanism_is_rejected_even_with_zero_applied_load(zero_load, capsys):
    document = benchmark_model()
    document["elements"][0]["releases_i"] = ["RZ"]
    if zero_load:
        document["loads"] = []
    model = compiled(document)
    with pytest.raises(BackendError) as error:
        solve(model, ("case:1",))
    assert error.value.code == "NUMERICAL_INSTABILITY"
    assert capsys.readouterr().out == ""


def test_release_does_not_silently_remove_unstable_joint_dof():
    document = benchmark_model()
    document["elements"][0]["releases_j"] = ["RZ"]
    with pytest.raises(BackendError) as error:
        solve(compiled(document), ("case:1",))
    assert error.value.code == "NUMERICAL_INSTABILITY"


def test_prescribed_displacements_are_explicitly_unverified():
    model = compiled(
        benchmark_model(),
        CompileSettings(
            prescribed_displacements=(
                PrescribedDisplacement(node_id="node:i", dof="UY", value=0.001),
            )
        ),
    )
    assert PyniteAdapter().validate(model, ())[0].code == "UNSUPPORTED_FEATURE"


@pytest.mark.parametrize("kind", ["J_missing", "J_zero", "nu_missing", "G_inconsistent"])
def test_missing_or_inconsistent_material_and_torsion_properties_are_never_guessed(kind):
    document = benchmark_model()
    if kind == "J_missing":
        document["sections"][0].pop("J")
    elif kind == "J_zero":
        document["sections"][0]["J"] = 0
    elif kind == "nu_missing":
        document["materials"][0].pop("nu")
    else:
        document["materials"][0]["G"] = 1e6
    if kind == "nu_missing":
        canonical = CanonicalModel.model_validate(document)
        from fea_backend.preprocessing.validation import ModelValidator

        assert not ModelValidator().report(canonical).compilation_ready
    else:
        with pytest.raises(ValidationError):
            CanonicalModel.model_validate(document)


def test_unknown_engine_exception_is_sanitized(monkeypatch):
    from Pynite import FEModel3D

    def fail(*args, **kwargs):
        print("PRIVATE filesystem path and token")
        raise RuntimeError("PRIVATE filesystem path and token")

    model = compiled(benchmark_model())
    monkeypatch.setattr(FEModel3D, "analyze_linear", fail)
    with pytest.raises(BackendError) as error:
        solve(model, ("case:1",))
    assert error.value.code == "ENGINE_EXECUTION_FAILED"
    assert "PRIVATE" not in str(error.value.as_dict())


def test_nonfinite_upstream_displacement_is_rejected(monkeypatch):
    from Pynite import FEModel3D

    original = FEModel3D.D

    def corrupt(self, combo_name="Combo 1"):
        result = original(self, combo_name).copy()
        result[6, 0] = np.nan
        return result

    model = compiled(benchmark_model())
    monkeypatch.setattr(FEModel3D, "D", corrupt)
    with pytest.raises(BackendError) as error:
        solve(model, ("case:1",))
    assert error.value.code == "NONFINITE_RESULT"


@pytest.mark.parametrize("cases", [(), ("case:1", "case:1"), ("missing",)])
def test_missing_duplicate_and_unknown_cases_are_rejected(cases):
    with pytest.raises(BackendError) as error:
        solve(compiled(benchmark_model()), cases)
    assert error.value.code == "INPUT_INVALID"
