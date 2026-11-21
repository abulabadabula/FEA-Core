import subprocess
import sys

import pytest
from pydantic import ValidationError

from fea_backend.domain.contracts import ResultBundle, ResultField
from fea_backend.domain.results import PostprocessSettings, QualityMetric, QualityPolicy
from fea_backend.postprocessing.processor import normalize
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from fea_backend.solvers.registry import production_registry
from tests.numerical.postprocessing.helpers import planned


@pytest.mark.parametrize(
    "values,mask",
    [((0.0, None, None), (True, False, False)), ((None, None, None), (False, False, False))],
)
def test_explicit_mask_preserves_real_zero_and_non_model_dofs(values, mask):
    field = ResultField(
        field="nodal_rotation",
        unit="rad",
        coordinate_system="global",
        location="node",
        entity_id="node:1",
        case_id="case:1",
        components=values,
        availability=mask,
        component_names=("RX", "RY", "RZ"),
    )
    assert ResultField.model_validate_json(field.model_dump_json()) == field


@pytest.mark.parametrize(
    "values,mask",
    [
        ((0.0, None, None), (False, False, False)),
        ((None, None, None), (True, False, False)),
        ((float("nan"), None, None), (True, False, False)),
    ],
)
def test_zero_or_nonfinite_is_not_an_unavailable_value(values, mask):
    with pytest.raises(ValidationError):
        ResultField(
            field="nodal_rotation",
            unit="rad",
            coordinate_system="global",
            location="node",
            entity_id="node:1",
            case_id="case:1",
            components=values,
            availability=mask,
            component_names=("RX", "RY", "RZ"),
        )


def test_unknown_dynamic_combination_kind_and_relaxed_policy_are_not_accepted():
    with pytest.raises(ValidationError):
        PostprocessSettings.model_validate(
            dict(
                combinations=[
                    dict(id="combo:bad", kind="spectrum", terms=[dict(case_id="case:1", factor=1)])
                ]
            )
        )
    with pytest.raises(ValidationError):
        QualityPolicy(failure_relative=0.1)
    with pytest.raises(ValidationError):
        QualityMetric(
            name="bad",
            unit="N",
            error=10,
            scale=1,
            warning_limit=1,
            failure_limit=2,
            status="passed",
            basis="test",
        )


def test_portable_spatial_processing_in_fresh_process_without_pynite_transport_or_database(
    tmp_path,
):
    registry = production_registry(("native-3d",))
    raw, manifest, model, plan = planned(registry, benchmark_model(), engine="native-3d")
    for name, value in (("raw", raw), ("manifest", manifest), ("model", model), ("plan", plan)):
        (tmp_path / f"{name}.json").write_text(value.model_dump_json(), encoding="utf-8")
    code = """
import importlib.abc,sys
from pathlib import Path
class Blocked(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        if fullname.split('.')[0] in {'Pynite','fastapi','sqlalchemy'}:
            raise ModuleNotFoundError('TEST ONLY backend boundary check')
sys.meta_path.insert(0,Blocked())
from fea_backend.domain.contracts import RawResult,ResultManifest,AnalysisModel,AnalysisPlan
from fea_backend.postprocessing.processor import normalize
p=Path(sys.argv[1])
r=normalize(RawResult.model_validate_json((p/'raw.json').read_bytes()),
ResultManifest.model_validate_json((p/'manifest.json').read_bytes()),
model=AnalysisModel.model_validate_json((p/'model.json').read_bytes()),
plan=AnalysisPlan.model_validate_json((p/'plan.json').read_bytes()))
assert r.quality=='passed'
assert 'Pynite' not in sys.modules and 'sqlalchemy' not in sys.modules
print('portable spatial result passed')
"""
    result = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)], capture_output=True, text=True, timeout=45
    )
    assert result.returncode == 0, result.stderr
    assert "portable spatial result passed" in result.stdout
    bundle = normalize(raw, manifest, model=model, plan=plan)
    serialized = bundle.model_dump(mode="json")
    serialized["quality"] = "failed"
    with pytest.raises(ValidationError):
        ResultBundle.model_validate(serialized)
    assert bundle.normalization.summary.stress_scope == "axial_contribution_only_no_fibers"
