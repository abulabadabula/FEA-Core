import copy
import json
import math
from pathlib import Path

import pytest

from fea_backend.domain.compilation import CompileSettings
from fea_backend.domain.serialization import content_hash
from fea_backend.postprocessing.processor import normalize
from fea_backend.preprocessing.importers import import_document
from fea_backend.solvers.registry import production_registry
from tests.numerical.postprocessing.helpers import planned

ROOT = Path(__file__).resolve().parents[2]


def document():
    value = json.loads((ROOT / "examples/clients/cantilever-fea3d.json").read_bytes())
    section = value["library"]["sections"][0]
    section.update(
        type="Rectangular",
        name="R03 synthetic 200x300",
        area=60000,
        Ix=450000000,
        Iy=200000000,
        dimensions=dict(width=200, height=300),
        torsion=dict(J=100000000, unit="mm4", source="Synthetic explicit J for input test"),
        shear=dict(
            Ay=10000,
            Az=12000,
            unit="mm2",
            source="Synthetic declared effective areas",
            basis="effective_includes_shear_correction",
        ),
    )
    value["library"]["sections"] = [section]
    value["model"]["nodes"][1]["x"] = 0.6
    return value


def imported(value):
    return import_document(json.dumps(value).encode(), "frontend-fea3d-workspace-v1")


def test_regional_catalog_provenance_round_trips_without_changing_solver_properties():
    reference = dict(id="us:material:ASTM A992", region="US", standard="ASTM A992", edition="A992")
    value = document()
    baseline = imported(value).canonical_model
    value["library"]["materials"][0]["catalog"] = reference
    value["library"]["sections"][0]["catalog"] = dict(reference, id="us:section:W:W12X26")
    result = imported(value)
    assert result.canonical_model is not None and result.canonical_model == baseline
    assert json.loads(result.source_json) == value

    planar = json.loads((ROOT / "examples/source/fea2d-frame.json").read_bytes())
    baseline = import_document(json.dumps(planar).encode(), "frontend-fea2d-v1").canonical_model
    planar["library"] = value["library"]
    planar["frames"][0]["materialSource"] = dict(id="imported-material", name="ASTM A992")
    planar["frames"][0]["sectionSource"] = dict(id="imported-section", name="W12X26")
    result = import_document(json.dumps(planar).encode(), "frontend-fea2d-v1")
    assert result.canonical_model is not None and result.canonical_model == baseline
    assert json.loads(result.source_json) == planar


def test_r03_units_provenance_and_lossless_source_roundtrip():
    value = document()
    result = imported(value)
    model = result.canonical_model
    assert model is not None, result.issues
    section = model.sections[0]
    material = next(m for m in model.materials if m.id == section.material_id)
    assert material.E == 200e9 and material.mass_density == 7850
    assert (section.A, section.Iy, section.Iz, section.J) == pytest.approx(
        (0.06, 0.00045, 0.0002, 0.0001)
    )
    assert (section.Ay, section.Az) == pytest.approx((0.01, 0.012))
    assert section.torsion_source.method == "explicit"
    assert section.torsion_source.version == "section-input/1"
    assert section.shear_area_source.unit == "mm2"
    assert json.loads(result.source_json) == value
    assert content_hash(model) == content_hash(
        imported(json.loads(result.source_json)).canonical_model
    )
    changed = copy.deepcopy(value)
    changed["library"]["sections"][0]["torsion"]["source"] += " revised"
    assert content_hash(imported(changed).canonical_model) != content_hash(model)
    two = import_document(
        (ROOT / "examples/source/fea2d-frame.json").read_bytes(), "frontend-fea2d-v1"
    )
    assert two.canonical_model.materials[0].E == material.E  # kN/m² and MPa boundaries


@pytest.mark.parametrize(
    "path,value,pointer",
    [
        (("torsion", "J"), 0, "/torsion/J"),
        (("torsion", "J"), True, "/torsion/J"),
        (("torsion", "source"), " ", "/torsion"),
        (("torsion", "method"), "Iy+Iz", "/torsion/method"),
        (("shear", "Ay"), -1, "/shear/Ay"),
        (("shear", "Az"), None, "/shear/Az"),
        (("shear", "basis"), None, "/shear/basis"),
        (("shear", "source"), "", "/shear"),
    ],
)
def test_r03_invalid_properties_locate_original_input(path, value, pointer):
    data = document()
    data["library"]["sections"][0][path[0]][path[1]] = value
    result = imported(data)
    assert result.canonical_model is None
    assert result.issues[0].pointer == "/library/sections/0" + pointer


def test_r03_missing_j_never_uses_polar_inertia_and_nonfinite_is_rejected():
    data = document()
    del data["library"]["sections"][0]["torsion"]
    result = imported(data)
    assert result.canonical_model is None
    assert any(
        i.code == "SECTION_PROPERTY_MISSING" and i.pointer.endswith("/J") for i in result.issues
    )
    data = document()
    data["library"]["sections"][0]["torsion"]["J"] = math.inf
    assert imported(data).canonical_model is None


def test_r03_existing_circular_j_has_independent_polar_integral():
    value = json.loads((ROOT / "examples/clients/cantilever-fea3d.json").read_bytes())
    model = imported(value).canonical_model
    assert model is not None
    # Integral of r² over a disk, independent of importer/calculator functions.
    expected = 2 * math.pi * (0.05**4) / 4
    assert model.sections[0].J == pytest.approx(expected, rel=1e-14)


@pytest.mark.parametrize("theory", ["unknown", [], {}, True])
def test_r03_invalid_formulation_is_a_located_input_error(theory):
    value = document()
    value["model"]["frames"][0]["formulation"] = theory
    result = imported(value)
    assert result.canonical_model is None
    assert result.issues[0].pointer == "/model/frames/0/formulation"


def test_r03_geometric_angle_inertias_are_not_silently_treated_as_principal():
    value = document()
    value["library"]["sections"][0]["type"] = "L-Section"
    result = imported(value)
    assert result.canonical_model is None
    assert result.issues[0].code == "SECTION_PRINCIPAL_AXES_REQUIRED"
    assert result.issues[0].pointer == "/library/sections/0/type"


@pytest.fixture(scope="module")
def registry():
    return production_registry(("native-3d", "native-connected-3d"))


@pytest.mark.parametrize("theory", ["euler_bernoulli", "timoshenko"])
def test_r03_imported_short_beam_matches_independent_flexibility(registry, theory):
    value = document()
    value["model"]["frames"][0]["formulation"] = theory
    model = imported(value).canonical_model
    assert model is not None
    raw, manifest, compiled, plan = planned(
        registry,
        model.model_dump(mode="json"),
        engine="native-connected-3d" if theory == "timoshenko" else "native-3d",
        compile_settings=CompileSettings(constraint_policy="spatial_rigid_3d")
        if theory == "timoshenko"
        else CompileSettings(),
    )
    bundle = normalize(raw, manifest, model=compiled, plan=plan)
    assert bundle.quality == "passed", bundle.issues
    tip = next(
        r for r in bundle.fields if r.field == "nodal_translation" and r.entity_id == "node:2"
    )
    expected = -1000 * 0.6**3 / (3 * 200e9 * 0.0002)
    if theory == "timoshenko":
        expected -= 1000 * 0.6 / ((200e9 / 2.6) * 0.01)
    assert tip.components[1] == pytest.approx(expected, rel=2e-10, abs=1e-14)
    assert model.sections[0].A == 0.06
