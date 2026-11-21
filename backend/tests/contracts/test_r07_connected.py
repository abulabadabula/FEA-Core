"""Actual frontend source and TS plans -> existing connected native solver, no vendor oracle."""

import json

import numpy as np
import pytest

from fea_backend.preprocessing.importers import import_document
from fea_backend.solvers.registry import production_registry
from tests.contracts.test_r06_surfaces import frontend_requests, solve
from tests.evidence import completion_evidence
from tests.r07_cases import FILES, column_expected, document, floor_expected, original


@pytest.fixture(scope="module")
def cases(tmp_path_factory):
    registry = production_registry(("native-connected-3d",))
    assert registry.available(), registry.excluded
    models = []
    for kind in FILES:
        imported = import_document(
            json.dumps(document(kind)).encode(), "frontend-fea3d-workspace-v1"
        )
        assert imported.canonical_model is not None, (kind, imported.issues)
        models.append(imported.canonical_model)
    requests = frontend_requests(models, registry, tmp_path_factory.mktemp("r07") / "requests.json")
    return registry, dict(zip(FILES, zip(models, requests, strict=True), strict=True))


@pytest.mark.parametrize("kind", list(FILES))
def test_r07_actual_source_plan_and_connected_results(cases, kind):
    registry, inputs = cases
    model, request = inputs[kind]
    bundle, compiled, plan = solve(registry, model, request)
    observations = []
    assert plan.solver.engine == "native-connected-3d"
    assert plan.execution.settings.compiler.constraint_policy == "spatial_rigid_3d"
    assert (
        model
        == import_document(
            json.dumps(document(kind)).encode(), "frontend-fea3d-workspace-v1"
        ).canonical_model
    )
    if kind == "floor":
        expected = floor_expected()
        source = document(kind)["model"]
        ref = source["constraints"][0]["referenceNodeId"]
        rows = {r.entity_id: r for r in bundle.fields if r.field == "nodal_translation"}
        rotation = next(
            r for r in bundle.fields if r.field == "nodal_rotation" and r.entity_id == f"node:{ref}"
        )
        assert np.array(
            [*rows[f"node:{ref}"].components[:2], rotation.components[2]]
        ) == pytest.approx(expected, rel=2e-9, abs=1e-12)
        actual = np.array([*rows[f"node:{ref}"].components[:2], rotation.components[2]])
        observations.append(
            dict(
                field="floor_UX_UY_RZ",
                expected=expected.tolist(),
                actual=actual.tolist(),
                absolute_errors=np.abs(actual - expected).tolist(),
            )
        )
        p = next(n for n in source["nodes"] if n["id"] == ref)
        for id in source["constraints"][0]["nodes"]:
            n = next(n for n in source["nodes"] if n["id"] == id)
            assert rows[f"node:{id}"].components[:2] == pytest.approx(
                (
                    expected[0] - (n["y"] - p["y"]) * expected[2],
                    expected[1] + (n["x"] - p["x"]) * expected[2],
                ),
                rel=2e-9,
                abs=1e-12,
            )
    if kind == "modified":
        observed = next(
            r for r in bundle.fields if r.field == "nodal_translation" and r.entity_id == "node:2"
        ).components[1]
        expected = -1000 * 3**3 / (3 * 200e9 * 8e-6 * 0.35) - 1000 * 3 / (
            (200e9 / 2.6) * 2e-5 * 0.5
        )
        assert observed == pytest.approx(expected, rel=2e-9)
        observations.append(
            dict(
                field="Timoshenko_tip_UY",
                expected=expected,
                actual=observed,
                absolute_error=abs(observed - expected),
            )
        )
    if kind == "columns":
        for level in (1, 2, 3):
            row = next(
                r
                for r in bundle.fields
                if r.field == "story_translation" and r.entity_id == f"story{level}"
            )
            assert row.components[0] == pytest.approx(column_expected(level), rel=2e-9)
            observations.append(
                dict(
                    field="story_translation_UX",
                    story=level,
                    expected=column_expected(level),
                    actual=row.components[0],
                    absolute_error=abs(row.components[0] - column_expected(level)),
                )
            )
    if kind in ("columns", "building"):
        for level in (1, 2, 3):
            expected = np.zeros(6)
            doc = original(kind)
            points = {n["id"]: np.array(n["coordinates"]) for n in doc["nodes"]}
            for load in doc["loads"]:
                if points[load["target_id"]][2] > (level - 1) * 3:
                    force = np.array(load["force"])
                    expected[:3] += force
                    expected[3:] += np.array(load["moment"]) + np.cross(
                        points[load["target_id"]] - [0, 0, (level - 1) * 3], force
                    )
            actual = []
            for field in ("story_force", "story_moment"):
                actual.extend(
                    next(
                        r
                        for r in bundle.fields
                        if r.field == field and r.entity_id == f"story{level}"
                    ).components
                )
            assert actual == pytest.approx(expected, rel=2e-9, abs=1e-7)
            observations.append(
                dict(
                    field="cut_wrench",
                    story=level,
                    expected=expected.tolist(),
                    actual=actual,
                    absolute_errors=np.abs(np.array(actual) - expected).tolist(),
                )
            )
        if kind == "building":
            assert {
                r.building_location.interface for r in bundle.fields if r.field == "pier_force"
            } == {"top", "bottom"}
    if kind in ("eccentric", "rigid-uniform", "body"):
        assert all(
            r.station_reference == "elastic_face"
            for r in bundle.fields
            if r.location == "member_station"
        )
        assert any(
            r.generated_for_member and r.rigid_reference_node_id
            for r in bundle.fields
            if r.field == "constraint_force"
        )
    if kind == "body":
        forces = {
            r.entity_id: r.components[2] for r in bundle.fields if r.field == "constraint_force"
        }
        # Wall top at x=0,2, reference x=1, beam tip x=4: sum=-1000N, moment=3000Nm.
        actual = np.array([forces["node:3"], forces["node:4"]])
        expected = np.array([-2000.0, 1000.0])
        assert actual == pytest.approx(expected, rel=2e-9, abs=1e-7)
        observations.append(
            dict(
                field="Body_wall_top_FZ",
                expected=expected.tolist(),
                actual=actual.tolist(),
                absolute_errors=np.abs(actual - expected).tolist(),
            )
        )
    if kind == "rigid-uniform":
        # Full physical centroid line including both fully rigid zones, not elastic length only.
        q = np.array([0.0, -1000.0, -7850 * 0.01 * 9.80665])
        force = -3 * q
        couple = -np.cross(np.array([1.5, 0.0, 0.0]), 3 * q)
        f = next(r for r in bundle.fields if r.field == "support_force" and r.entity_id == "node:1")
        m = next(
            r for r in bundle.fields if r.field == "support_moment" and r.entity_id == "node:1"
        )
        assert f.components == pytest.approx(force, rel=2e-9, abs=1e-7)
        assert m.components == pytest.approx(couple, rel=2e-9, abs=1e-7)
        actual = np.array([*f.components, *m.components])
        expected = np.r_[force, couple]
        observations.append(
            dict(
                field="physical_support_wrench_UDL_and_gravity",
                expected=expected.tolist(),
                actual=actual.tolist(),
                absolute_errors=np.abs(actual - expected).tolist(),
            )
        )
    assert compiled.spatial_reduction is not None
    (completion_evidence("R07") / f"physics-{kind}.json").write_text(
        json.dumps(dict(kind=kind, quality=bundle.quality, observations=observations), indent=2)
        + "\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    "change", ["offset", "rigid-length", "factor", "basis", "building-level", "reference"]
)
def test_r07_source_invalid_spatial_fields_have_located_errors(change):
    value = document(
        "building"
        if change == "building-level"
        else "eccentric"
        if change in ("offset", "rigid-length")
        else "floor"
        if change == "reference"
        else "modified"
    )
    model = value["model"]
    if change == "offset":
        model["frames"][0]["endGeometry"]["offset_i"] = [0, 0, True]
    elif change == "rigid-length":
        model["frames"][0]["endGeometry"]["rigid_length_i"] = -1
    elif change == "factor":
        model["frames"][0]["stiffnessModifiers"]["axial"] = 0
    elif change == "basis":
        model["frames"][0]["stiffnessModifiers"]["basis"] = ""
    elif change == "building-level":
        model["building"]["stories"][1]["elevation"] = 0
    else:
        model["constraints"][0]["referenceNodeId"] = 999
    result = import_document(json.dumps(value).encode(), "frontend-fea3d-workspace-v1")
    assert result.canonical_model is None
    assert result.issues and all(i.pointer for i in result.issues)
