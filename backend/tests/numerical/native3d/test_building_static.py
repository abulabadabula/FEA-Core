"""Building statics: analytical displacement, independent wrenches and traceable monitors."""

import os
import subprocess
import sys
from copy import deepcopy
from uuid import UUID

import numpy as np
import pytest
from pydantic import ValidationError

from fea_backend.domain.building_results import PIER_FIELDS, STORY_FIELDS
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import ResultBundle, ResultField
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.results import PostprocessSettings
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.postprocessing.processor import normalize
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.connected3d.adapter import ENGINE
from fea_backend.solvers.native.connected3d.building_benchmarks import (
    benchmark,
    column_displacement,
)
from fea_backend.solvers.native.connected3d.verification import POLICY
from fea_backend.solvers.registry import production_registry
from tests.numerical.postprocessing.helpers import planned


@pytest.fixture(scope="module")
def registry():
    registry = production_registry((ENGINE,))
    assert registry.available(), registry.excluded
    return registry


def run(registry, doc, policy=None):
    fields = STORY_FIELDS + (PIER_FIELDS if doc.get("building", {}).get("piers") else ())
    raw, manifest, model, plan = planned(
        registry, doc, engine=ENGINE, compile_settings=POLICY, outputs=fields, policy=policy
    )
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed", [
        m for m in bundle.normalization.quality.metrics if m.status != "passed"
    ]
    return raw, manifest, model, plan, bundle


def row(bundle, field, story=1, case="case:1"):
    return next(
        r
        for r in bundle.fields
        if r.field == field and r.entity_id == f"story{story}" and r.case_id == case
    )


@pytest.mark.parametrize("factor", (1, -2, 0))
@pytest.mark.parametrize("timoshenko", (False, True))
def test_multistory_analytical_displacement_drift_and_cuts(registry, factor, timoshenko):
    doc = benchmark("columns")
    doc["load_cases"][0]["patterns"][0]["factor"] = factor
    if timoshenko:
        doc["sections"][0].update(
            Ay=0.008, Az=0.008, shear_area_basis="effective_includes_shear_correction"
        )
        for e in doc["elements"]:
            e["formulation"] = "timoshenko"
    bundle = run(registry, doc)[-1]
    expected_previous = 0
    for level in range(1, 4):
        expected = column_displacement(level)
        if timoshenko:
            expected += sum(
                j * 1000 * min(level, j) * 3 / (2 * (200e9 / 2.6) * 0.008) for j in range(1, 4)
            )
        assert row(bundle, "story_translation", level).components[0] == pytest.approx(
            factor * expected, rel=2e-9, abs=1e-12
        )
        assert row(bundle, "story_drift_ratio", level).components[0] == pytest.approx(
            factor * (expected - expected_previous) / 3, rel=2e-9, abs=1e-12
        )
        assert row(bundle, "story_force", level).components == pytest.approx(
            (factor * sum(j * 1000 for j in range(level, 4)), 0, 0), abs=1e-7
        )
        assert row(bundle, "story_moment", level).components[1] == pytest.approx(
            factor * sum(j * 1000 * (j - level + 1) * 3 for j in range(level, 4)), abs=1e-7
        )
        expected_previous = expected
    assert ResultBundle.model_validate_json(bundle.model_dump_json()) == bundle
    control = next(
        e.maximum
        for e in bundle.normalization.summary.extrema
        if e.field == "story_max_drift_ratio"
    )
    assert control.building_location.monitor_pair_id is not None and control.coordinates is not None


@pytest.mark.parametrize("mode", ("frame-wall", "rigid-gravity"))
@pytest.mark.parametrize("mesh", (1, 2))
def test_mixed_wall_frame_independent_physical_load_resultants(registry, mode, mesh):
    doc = benchmark(mode, mesh)
    bundle = run(registry, doc)[-1]
    nodes = {n["id"]: np.array(n["coordinates"]) for n in doc["nodes"]}
    sections = {s["id"]: s for s in doc["sections"]}
    for level in range(1, 4):
        origin = np.array([0, 0, (level - 1) * 3])
        expected_force, expected_moment = np.zeros(3), np.zeros(3)
        for load in doc["loads"]:
            if load["kind"] == "nodal" and nodes[load["target_id"]][2] > origin[2]:
                force = np.array(load["force"])
                expected_force += force
                expected_moment += np.array(load["moment"]) + np.cross(
                    nodes[load["target_id"]] - origin, force
                )
        for element in doc["elements"]:
            points = np.array([nodes[n] for n in element["node_ids"]])
            if points[:, 2].max() <= origin[2]:
                continue
            section = sections[element["section_id"]]
            force = np.zeros(3)
            if mode == "rigid-gravity":
                if element["kind"] == "frame3d":
                    force[2] = -2500 * 9.81 * section["A"] * np.linalg.norm(points[1] - points[0])
                else:
                    force[2] = (
                        -2500
                        * 9.81
                        * section["thickness"]
                        * np.linalg.norm(np.cross(points[1] - points[0], points[3] - points[0]))
                    )
                if element["id"] == "column0_2":
                    force += np.array([150, 30, 0])
            expected_force += force
            expected_moment += np.cross(points.mean(axis=0) - origin, force)
        np.testing.assert_allclose(
            row(bundle, "story_force", level).components, expected_force, rtol=1e-9, atol=1e-7
        )
        np.testing.assert_allclose(
            row(bundle, "story_moment", level).components, expected_moment, rtol=1e-9, atol=1e-7
        )
    pier_rows = [r for r in bundle.fields if r.field == "pier_force"]
    assert len(pier_rows) == 12
    assert {r.building_location.interface for r in pier_rows} == {"top", "bottom"}


def test_monitor_maximum_and_shifted_moment_origin(registry):
    doc = benchmark()
    base = run(registry, doc)[-1]
    shifted = deepcopy(doc)
    for story in shifted["building"]["stories"]:
        story["origin_xy"] = [7, -4]
    moved = run(registry, shifted)[-1]
    for level in range(1, 4):
        force = np.array(row(base, "story_force", level).components)
        expected = np.array(row(base, "story_moment", level).components) - np.cross(
            [7, -4, 0], force
        )
        np.testing.assert_allclose(
            row(moved, "story_moment", level).components, expected, atol=1e-7
        )
        ratios = [
            r
            for r in base.fields
            if r.field == "story_drift_ratio" and r.entity_id == f"story{level}"
        ]
        maximum = [
            r
            for r in base.fields
            if r.field == "story_max_drift_ratio" and r.entity_id == f"story{level}"
        ]
        assert len(maximum) == 1
        r = maximum[0]
        assert r.co_occurring_vector is False and r.coordinates is None
        for i, control in enumerate(r.building_controls):
            assert abs(r.components[i]) == pytest.approx(max(abs(v.components[i]) for v in ratios))
            actual = next(
                v
                for v in ratios
                if v.building_location.monitor_pair_id == control.location.monitor_pair_id
            )
            assert actual.components[i] == r.components[i]


def test_signed_source_combination(registry):
    doc = benchmark()
    doc["load_combinations"] = [
        dict(id="case:reverse", kind="linear_add", cases=[dict(case_id="case:1", factor=-1.5)])
    ]
    bundle = run(registry, doc)[-1]
    for field in ("story_translation", "story_force", "story_moment"):
        np.testing.assert_allclose(
            row(bundle, field, case="case:reverse").components,
            np.array(row(bundle, field).components) * -1.5,
            atol=1e-7,
        )


def test_pier_base_sum_plus_column_actions_equals_story(registry):
    raw, _, model, _, bundle = run(registry, benchmark())
    xyz = {n.source_id: np.array(n.coordinates) for n in model.nodes}
    for level in range(1, 4):
        origin = np.array([0, 0, (level - 1) * 3])
        forces, moments = np.zeros(3), np.zeros(3)
        for r in bundle.fields:
            if (
                r.field in PIER_FIELDS
                and r.building_location.story_id == f"story{level}"
                and r.building_location.interface == "bottom"
            ):
                if r.field == "pier_force":
                    forces += r.components
                else:
                    moments += r.components
        for member in raw.shell_data.submembers:
            if member.entity_id.startswith("column") and member.entity_id.endswith(f"_{level}"):
                a = -np.array(member.cases[0].end_actions[:6]).reshape(2, 3) @ np.array(
                    member.local_axes
                )
                forces += a[0]
                moments += a[1] + np.cross(xyz[member.node_ids[0]] - origin, a[0])
        np.testing.assert_allclose(forces, row(bundle, "story_force", level).components, atol=1e-7)
        np.testing.assert_allclose(
            moments, row(bundle, "story_moment", level).components, atol=1e-7
        )


def test_wall_mesh_refinement_compliance(registry):
    compliances = []
    for mesh in (1, 2, 4):
        raw, _, _, _, _ = run(registry, benchmark(mesh=mesh))
        c = raw.shell_data.cases[0]
        compliances.append(np.dot(c.applied_loads, c.displacements))
    assert 0 < compliances[1] - compliances[0]
    assert 0 < compliances[2] - compliances[1] < compliances[1] - compliances[0]


@pytest.mark.parametrize(
    "fault",
    (
        "reference",
        "pair",
        "diaphragm",
        "crossing",
        "pier-story",
        "overlap",
        "disconnected",
        "id",
        "height",
    ),
)
def test_invalid_building_rejected_before_solve(fault):
    doc = benchmark()
    stories, piers = doc["building"]["stories"], doc["building"]["piers"]
    if fault == "reference":
        stories[0]["reference_node_id"] = "missing"
    elif fault == "pair":
        stories[0]["drift_pairs"][0]["bottom_node_id"] = "c1_0"
    elif fault == "diaphragm":
        stories[0]["diaphragm_id"] = "floor2"
    elif fault == "crossing":
        doc["elements"][0]["node_ids"][1] = "c0_2"
    elif fault == "pier-story":
        piers[0]["story_id"] = "story3"
    elif fault == "overlap":
        piers.append(dict(piers[0], id="duplicated"))
    elif fault == "disconnected":
        piers[0]["element_ids"] += piers[3]["element_ids"]
        piers.pop(3)
    elif fault == "id":
        stories[0]["id"] = "c0_1"
    elif fault == "height":
        stories[0]["elevation"] = 4
    source = CanonicalModel.model_validate(doc)
    result = compile_model(
        source,
        CompileRequest(
            revision_id=UUID(int=25), revision_hash=content_hash(source), settings=POLICY
        ),
    )
    assert result.model is None
    assert any(i.code == "BUILDING_DEFINITION_INVALID" for i in result.report.issues)


def test_missing_definition_cannot_advertise_story_output(registry):
    doc = benchmark("columns")
    doc.pop("building")
    with pytest.raises(AssertionError, match="outputs:story_force"):
        planned(registry, doc, engine=ENGINE, compile_settings=POLICY, outputs=("story_force",))


def test_building_output_budget_and_provenance_validation(registry):
    with pytest.raises(BackendError) as failure:
        run(registry, benchmark(), PostprocessSettings(max_field_rows=1))
    assert failure.value.code == "POSTPROCESSING_RESOURCE_LIMIT"
    bundle = run(registry, benchmark())[-1]
    payload = row(bundle, "story_force").model_dump(mode="json")
    payload.pop("building_location")
    with pytest.raises(ValidationError, match="BUILDING_RESULT_INVALID"):
        ResultField.model_validate(payload)


@pytest.mark.parametrize("thin", (False, True))
def test_distributed_wall_load_and_support_above_cut(registry, thin):
    doc = benchmark()
    if thin:
        doc["sections"][1]["behavior"] = "Shell-Thin"
        for e in doc["elements"]:
            if e["kind"] == "surface":
                e["formulation"] = "Shell-Thin"
    doc["loads"].append(
        dict(
            id="wall-traction",
            kind="surface_traction",
            target_id="wallX0_0",
            pattern_id="pattern:1",
            coordinate_system="global",
            value=[10, 20, -30],
        )
    )
    doc["supports"].append(dict(node_id="c0_2", fixed_dofs=["UZ"]))
    raw, _, model, _, bundle = run(registry, doc)
    reaction_index = next(
        e.index for e in model.dof_map.entries if e.node_id == "c0_2" and e.dof == "UZ"
    )
    reaction = raw.shell_data.connection_cases[0].support_reactions[reaction_index]
    expected = np.array([6000, 1800, 0]) + np.array([60, 120, -180]) + np.array([0, 0, reaction])
    np.testing.assert_allclose(row(bundle, "story_force").components, expected, atol=1e-7)
    expected_moment = (
        np.array([-12600, 42000, 200])
        + np.cross([0, -2, 1.5], [60, 120, -180])
        + np.cross([-3, -3, 6], [0, 0, reaction])
    )
    np.testing.assert_allclose(row(bundle, "story_moment").components, expected_moment, atol=1e-7)


def test_loaded_rigid_zone_crossing_floor_is_physically_clipped(registry):
    doc = benchmark("columns")
    element = next(e for e in doc["elements"] if e["id"] == "column0_2")
    element["end_geometry"] = dict(offset_i=[0, 0, -0.3], rigid_length_i=0.6, rigid_length_j=0.2)
    doc["loads"].append(
        dict(
            id="offset-zone-load",
            kind="uniform_frame",
            target_id="column0_2",
            pattern_id="pattern:1",
            coordinate_system="global",
            value=[100, 0, 0],
        )
    )
    bundle = run(registry, doc)[-1]
    # Physical load spans z=2.7..6; the second-story cut retains only z=3..6.
    assert row(bundle, "story_force", 1).components[0] == pytest.approx(6330, abs=1e-7)
    assert row(bundle, "story_force", 2).components[0] == pytest.approx(5300, abs=1e-7)
    assert row(bundle, "story_force", 3).components[0] == pytest.approx(3000, abs=1e-7)
    assert row(bundle, "story_moment", 1).components[1] == pytest.approx(
        42000 + 330 * 4.35, abs=1e-7
    )
    assert row(bundle, "story_moment", 2).components[1] == pytest.approx(
        24000 + 300 * 1.5, abs=1e-7
    )


def test_cut_tolerance_cannot_extrapolate_rigid_zone_load(registry):
    doc = benchmark("columns")
    element = next(e for e in doc["elements"] if e["id"] == "column0_2")
    element["end_geometry"] = dict(offset_i=[0, 0, 0.005], rigid_length_i=0.2, rigid_length_j=0.2)
    doc["loads"].append(
        dict(
            id="near-cut-load",
            kind="uniform_frame",
            target_id="column0_2",
            pattern_id="pattern:1",
            coordinate_system="global",
            value=[100, 0, 0],
        )
    )
    raw, manifest, model, plan = planned(
        registry,
        doc,
        engine=ENGINE,
        outputs=STORY_FIELDS,
        compile_settings=POLICY.model_copy(update=dict(length_tolerance=0.01)),
    )
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed"
    assert row(bundle, "story_force", 2).components[0] == pytest.approx(
        5000 + 2.995 * 100, abs=1e-7
    )
    assert row(bundle, "story_moment", 2).components[1] == pytest.approx(
        24000 + 299.5 * 1.5025, abs=1e-7
    )


def test_building_rows_reproduce_across_hash_seeds():
    code = """
import json
from tests.numerical.native3d.test_building_static import run, benchmark
from fea_backend.solvers.registry import production_registry
bundle = run(production_registry(("native-connected-3d",)), benchmark("rigid-gravity"))[-1]
print(json.dumps([r.model_dump(mode="json") for r in bundle.fields], sort_keys=True))
"""
    observations = []
    for seed in ("17", "93"):
        result = subprocess.run(
            [sys.executable, "-c", code],
            env={**os.environ, "PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        )
        observations.append(result.stdout)
    assert observations[0] == observations[1]


def test_general_quad_traction_uses_area_centroid(registry):
    doc = benchmark()
    for n in doc["nodes"]:
        if n["id"].startswith("wX"):
            n["coordinates"][0] *= 2 - n["coordinates"][2] / 6
    unloaded = run(registry, doc)[-1]
    doc["loads"].append(
        dict(
            id="wall-traction",
            kind="surface_traction",
            target_id="wallX0_0",
            pattern_id="pattern:1",
            coordinate_system="global",
            value=[10, 20, -30],
        )
    )
    loaded = run(registry, doc)[-1]
    force = np.array([10, 20, -30]) * 10.5
    # Symmetric trapezoid: width(z)=4-z/3, integral z*width dz / area = 10/7.
    moment = np.cross([0, -2, 10 / 7], force)
    np.testing.assert_allclose(
        np.array(row(loaded, "story_force").components) - row(unloaded, "story_force").components,
        force,
        atol=1e-7,
    )
    np.testing.assert_allclose(
        np.array(row(loaded, "story_moment").components) - row(unloaded, "story_moment").components,
        moment,
        atol=1e-7,
    )
