import json
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from fea_backend.cli import main
from fea_backend.domain.contracts import RawResult
from fea_backend.domain.numerics import NativeRawData

ROOT = Path(__file__).resolve().parents[3]


def arguments():
    return [
        "solve-model",
        str(ROOT / "examples/canonical/cantilever.json"),
        "--request",
        str(ROOT / "examples/plans/native-raw-request.json"),
        "--revision-id",
        "00000000-0000-0000-0000-000000000009",
        "--attempt-id",
        "00000000-0000-0000-0000-000000000109",
    ]


def test_real_offline_cli_generates_traceable_uncertified_results(capsys):
    assert main(arguments()) == 0
    result = RawResult.model_validate_json(capsys.readouterr().out)
    raw = result.native_data
    assert raw is not None and not raw.quality_certified
    tip = next(
        f for f in result.fields if f.entity_id == "node:2" and f.field == "nodal_translation"
    )
    assert tip.components[1] == pytest.approx(-1000 * 3**3 / (3 * 200e9 * 8.33e-6), rel=2e-11)
    assert raw.plan_id and raw.plan_hash and result.attempt_id.int == 0x109
    assert raw.members[0].cases[0].samples[5].x == 1.5
    assert RawResult.model_validate_json(result.model_dump_json()) == result


def test_cli_missing_file_is_stable(capsys, tmp_path):
    args = arguments()
    args[1] = str(tmp_path / "does-not-exist.json")
    assert main(args) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "SOURCE_READ_FAILED"


@pytest.mark.parametrize("change", ["version", "settings"])
def test_cli_unavailable_version_or_bad_settings_returns_no_result(capsys, tmp_path, change):
    request = json.loads((ROOT / "examples/plans/native-raw-request.json").read_text("utf-8"))
    if change == "version":
        request["solver"] = dict(
            mode="explicit", engine="native-2d", engine_version="missing", adapter_version="missing"
        )
    else:
        request["settings"]["solver_options"] = [dict(name="unsafe_python", value="arbitrary")]
    path = tmp_path / "request.json"
    path.write_text(json.dumps(request), encoding="utf-8")
    args = arguments()
    args[3] = str(path)
    assert main(args) == 2
    output = json.loads(capsys.readouterr().out)
    assert output["plan"] is None
    assert output["code"] == (
        "SOLVER_VERSION_UNAVAILABLE" if change == "version" else "SOLVER_CAPABILITY_UNSUPPORTED"
    )


def test_allowlisted_missing_numeric_library_is_excluded_without_crashing():
    code = """
import importlib.abc,sys
class Missing(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        if fullname.split('.')[0] in {'numpy','scipy'}:
            raise ModuleNotFoundError('TEST ONLY missing optional numerical installation')
sys.meta_path.insert(0,Missing())
from fea_backend.solvers.registry import production_registry
registry=production_registry(('native-2d',))
assert registry.available()==()
assert registry.excluded[0].code=='ENGINE_NOT_INSTALLED'
print('missing numerical dependency excluded')
"""
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "missing numerical dependency excluded"


@pytest.mark.parametrize("change", ["size", "vector", "case", "member"])
def test_raw_wire_mapping_cannot_silently_lose_data(capsys, change):
    assert main(arguments()) == 0
    raw = json.loads(capsys.readouterr().out)["native_data"]
    if change == "size":
        raw["dof_map"]["entries"].pop()
    elif change == "vector":
        raw["cases"][0]["displacements"].pop()
    elif change == "case":
        raw["cases"].append(raw["cases"][0])
    else:
        raw["members"][0]["cases"][0]["end_actions"].pop()
    with pytest.raises(ValidationError):
        NativeRawData.model_validate(raw)
