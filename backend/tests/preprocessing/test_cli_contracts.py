import json
import subprocess
import sys
from pathlib import Path

from fea_backend.cli import main
from fea_backend.domain.compilation import CompileRequest, CompileSettings, DofMap, ValidationReport
from fea_backend.domain.contracts import AnalysisModel

ROOT = Path(__file__).resolve().parents[2]


def test_cli_bad_units_are_located_without_echoing_input(cantilever, tmp_path, capsys):
    cantilever["units"]["length"] = "mm"
    path = tmp_path / "wrong-units.json"
    path.write_text(json.dumps(cantilever), encoding="utf-8")
    assert main(["validate-model", str(path)]) == 2
    result = json.loads(capsys.readouterr().out)
    assert any(i["pointer"] == "/units/length" for i in result["issues"])
    assert all("input" not in issue for issue in result["issues"])


def test_compiler_import_and_execution_without_transport_database_or_engines():
    code = """
import importlib.abc
import sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'fastapi','sqlalchemy','numpy','scipy','Pynite','openai'}:
            raise RuntimeError('Forbidden compiler dependency: '+fullname)
sys.meta_path.insert(0,Block())
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import content_hash
import json
from pathlib import Path
model=CanonicalModel.model_validate(json.loads(Path('examples/canonical/cantilever.json').read_text()))
result=compile_model(model,CompileRequest(revision_id='00000000-0000-0000-0000-000000000007',revision_hash=content_hash(model)))
assert result.report.compilation_ready
print('pure compiler execution passed')
"""
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "pure compiler execution passed"


def test_offline_validation_cli_has_no_solver_claim(capsys):
    assert main(["validate-model", str(ROOT / "examples/canonical/cantilever.json")]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["compilation_ready"] is True
    assert report["analysis_ready"] is False and report["stability_checked"] is False


def test_cli_full_fixture_matches_hand_derived_mapping_and_prescribed_values(capsys):
    assert (
        main(
            [
                "compile-model",
                str(ROOT / "examples/canonical/cantilever.json"),
                "--revision-id",
                "00000000-0000-0000-0000-000000000007",
                "--settings",
                str(ROOT / "examples/analysis/cantilever-settlement.json"),
            ]
        )
        == 0
    )
    compiled = json.loads(capsys.readouterr().out)["model"]
    expected = json.loads((ROOT / "examples/analysis/cantilever.expected.json").read_text("utf-8"))
    assert compiled["dofs"] == expected["dofs"]
    assert compiled["elements"][0]["dof_indices"] == expected["element_dof_indices"]
    assert compiled["loads"][0]["nodal_values"] == expected["nodal_values"]
    assert compiled["dof_map"]["entries"][1]["prescribed_value"] == -0.002


def test_cli_schema_error_and_file_error_are_explicit(tmp_path, capsys):
    path = tmp_path / "invalid.json"
    path.write_text('{"schema_version":"fea-model/99"}', encoding="utf-8")
    assert main(["validate-model", str(path)]) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "SCHEMA_VERSION_UNSUPPORTED"
    assert main(["validate-model", str(tmp_path / "missing.json")]) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "SOURCE_READ_FAILED"


def test_exported_preprocessing_schemas_match_real_types():
    for contract in (CompileSettings, CompileRequest, DofMap, ValidationReport, AnalysisModel):
        assert (
            json.loads(
                (ROOT / "contracts" / (contract.__name__ + ".schema.json")).read_text("utf-8")
            )
            == contract.model_json_schema()
        )
