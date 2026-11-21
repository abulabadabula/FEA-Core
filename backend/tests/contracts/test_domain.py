import copy
import json
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest
from pydantic import ValidationError

from fea_backend.domain.migrations import load_canonical
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import canonical_bytes, content_hash, digest
from fea_backend.domain.units import convert
from fea_backend.domain.validation import reference_issues
from fea_backend.errors import BackendError

ROOT = Path(__file__).resolve().parents[2]


def test_architecture_example_and_exported_schema(cantilever):
    model = load_canonical(cantilever)
    assert not reference_issues(model)
    schema = json.loads((ROOT / "contracts/CanonicalModel.schema.json").read_text("utf-8"))
    jsonschema.validate(cantilever, schema)
    assert schema == CanonicalModel.model_json_schema()


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_nonfinite_rejected_at_nested_fields(cantilever, value):
    cantilever["materials"][0]["E"] = value
    with pytest.raises(ValidationError) as failure:
        CanonicalModel.model_validate(cantilever)
    assert failure.value.errors()[0]["loc"] == ("materials", 0, "E")


def test_unknown_field_rejected(cantilever):
    cantilever["elements"][0]["invented_stiffness"] = 1
    with pytest.raises(ValidationError):
        CanonicalModel.model_validate(cantilever)


def test_missing_reference_is_located(cantilever):
    cantilever["elements"][0]["node_ids"][1] = "node:999"
    issues = reference_issues(CanonicalModel.model_validate(cantilever))
    assert issues[0].pointer == "/elements/0/node_ids/1"
    assert issues[0].entity_ids == ("node:999",)


def test_hash_order_negative_zero_and_sensitivity(cantilever):
    model = CanonicalModel.model_validate(cantilever)
    reordered = dict(reversed(list(cantilever.items())))
    reordered["nodes"] = list(reversed(reordered["nodes"]))
    assert content_hash(model) == content_hash(CanonicalModel.model_validate(reordered))
    changed = copy.deepcopy(cantilever)
    changed["nodes"][0]["coordinates"][0] = -0.0
    assert content_hash(model) == content_hash(CanonicalModel.model_validate(changed))
    for section, key in [("materials", "E"), ("loads", "force"), ("elements", "node_ids")]:
        changed = copy.deepcopy(cantilever)
        if key == "E":
            changed[section][0][key] += 0.0001
        elif key == "force":
            changed[section][0][key][1] -= 0.001
        else:
            changed[section][0][key].reverse()
        assert content_hash(model) != content_hash(CanonicalModel.model_validate(changed))
    assert (
        digest(b"abc") == "sha256:ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )
    assert b"fea-canonical-json/1" in canonical_bytes(model)


@pytest.mark.parametrize(
    "quantity,source,value,expected",
    [
        ("stress", "kN/m2", 200e6, 2e11),
        ("stress", "MPa", 200000, 2e11),
        ("area", "mm2", 60000, 0.06),
        ("inertia", "mm4", 450e6, 0.00045),
        ("moment", "kN*m", 2, 2000),
        ("angle", "deg", 180, 3.141592653589793),
    ],
)
def test_independent_units_and_round_trip(quantity, source, value, expected):
    targets = {"stress": "Pa", "area": "m2", "inertia": "m4", "moment": "N*m", "angle": "rad"}
    target = targets[quantity]
    assert convert(value, quantity, source, target) == pytest.approx(expected, rel=2e-15)
    assert convert(expected, quantity, target, source) == pytest.approx(value, rel=2e-15)


def test_units_and_version_cannot_be_guessed(cantilever):
    with pytest.raises(BackendError, match="incompatible"):
        convert(1, "force", "kN*m", "N")
    cantilever["schema_version"] = "fea-model/99"
    with pytest.raises(BackendError) as failure:
        load_canonical(cantilever)
    assert failure.value.code == "SCHEMA_VERSION_UNSUPPORTED"


def test_domain_import_without_transport_or_engines():
    code = """
import importlib.abc
import sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'fastapi', 'sqlalchemy', 'Pynite', 'openai'}:
            raise RuntimeError('Forbidden domain dependency: ' + fullname)
sys.meta_path.insert(0, Block())
import fea_backend.domain.models
import fea_backend.application.ports
"""
    subprocess.run([sys.executable, "-c", code], check=True, timeout=20)
