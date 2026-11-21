"""Actual source -> actual TS builder -> frozen native solver and independent formulae."""

import json
import subprocess
from uuid import UUID

import pytest

from fea_backend.application.analysis_plans.planner import Planner, require_frozen_adapter
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import PlanInput, ResultManifest
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.results import PostprocessSettings
from fea_backend.domain.serialization import content_hash
from fea_backend.postprocessing.processor import normalize
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.preprocessing.importers import import_document
from fea_backend.solvers.registry import production_registry
from tests.r06_cases import (
    BACKEND,
    KINDS,
    D,
    E,
    T,
    dimension,
    document,
    expected_tip,
    source_profile,
)


def imported(kind, **options):
    result = import_document(json.dumps(document(kind, **options)).encode(), source_profile(kind))
    assert result.canonical_model is not None, result.issues
    return result.canonical_model


def frontend_requests(models, registry, path):
    path.write_text(
        json.dumps(
            dict(
                models=[m.model_dump(mode="json") for m in models],
                capabilities=[r.capabilities.model_dump(mode="json") for r in registry.available()],
            )
        )
    )
    result = subprocess.run(
        [
            "node",
            "--experimental-strip-types",
            str(BACKEND.parent / "frontend/tests/static-plan-bridge.mjs"),
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    return [PlanInput.model_validate(r) for r in json.loads(result.stdout)]


@pytest.fixture(scope="module")
def cases(tmp_path_factory):
    registry = production_registry(("native-plane-2d", "native-shell-3d"))
    assert len(registry.available()) == 2, registry.excluded
    models = [imported(kind) for kind in KINDS]
    requests = frontend_requests(models, registry, tmp_path_factory.mktemp("r06") / "requests.json")
    return registry, models, requests


def planned(registry, model, request):
    request = request.model_copy(
        update={
            "settings": request.settings.model_copy(
                update={"postprocessing": PostprocessSettings()}
            )
        }
    )
    preview = Planner(registry).preview(
        model, UUID(int=6), content_hash(model), request, ResourceLimits()
    )
    assert preview.plan is not None, preview
    plan = preview.plan
    compiled = compile_model(
        model,
        CompileRequest(
            revision_id=plan.revision_id,
            revision_hash=plan.revision_hash,
            settings=request.settings.compiler,
        ),
    ).model
    assert compiled is not None
    adapter = require_frozen_adapter(plan, compiled, registry).adapter
    return compiled, plan, adapter


def solve(registry, model, request):
    compiled, plan, adapter = planned(registry, model, request)
    raw = adapter.solve(adapter.prepare(compiled, plan), UUID(int=61))
    bundle = normalize(
        raw,
        ResultManifest(
            result_id=UUID(int=62),
            revision_id=plan.revision_id,
            plan_id=plan.plan_id,
            attempt_id=raw.attempt_id,
            engine=plan.solver.engine,
            engine_version=plan.solver.engine_version,
            adapter_version=plan.solver.adapter_version,
            artifacts=(),
        ),
        model=compiled,
        plan=plan,
    )
    assert bundle.quality == "passed"
    return bundle, compiled, plan


@pytest.mark.parametrize("kind", KINDS)
def test_r06_source_builder_physics_sampling_and_actual_dof_masks(cases, kind):
    registry, models, requests = cases
    index = KINDS.index(kind)
    bundle, compiled, plan = solve(registry, models[index], requests[index])
    component, expected = expected_tip(kind)
    row = next(
        r for r in bundle.fields if r.field == "nodal_translation" and r.entity_id == "node:2"
    )
    assert row.components[row.component_names.index(component)] == pytest.approx(
        expected, rel=2e-10, abs=1e-14
    )
    active = (
        (True, True, False)
        if dimension(kind) == 2 or kind == "membrane"
        else (False, False, True)
        if kind == "plate-thin"
        else (True, True, True)
    )
    assert row.availability == active
    assert all(
        v is None for v, available in zip(row.components, active, strict=True) if not available
    )
    if dimension(kind) == 2:
        assert all(d.dof in ("UX", "UY") for d in compiled.dof_map.entries)
        points = [r for r in bundle.fields if r.field == "plane_stress"]
        assert len(points) == 4
        for point in points:
            assert point.components[point.component_names.index("SXX")] == pytest.approx(
                1 / T, rel=2e-10
            )
            assert point.components[point.component_names.index("SZZ")] == pytest.approx(
                0.25 / T if kind == "plane-strain" else 0, abs=1e-12
            )
    else:
        stress = [r for r in bundle.fields if r.field == "shell_surface_stress"]
        assert len(stress) == (8 if kind in ("membrane", "shell-thick") else 18)
        assert {r.surface_side for r in stress} == {"top", "bottom"}
        assert all(
            r.local_axes and r.coordinates and r.natural_coordinates and r.point_index is not None
            for r in stress
        )
        fields = {r.field for r in bundle.fields}
        assert ("shell_membrane_force" in fields) == (kind != "plate-thin")
        assert ("shell_bending_moment" in fields) == (kind != "membrane")
        if kind != "mixed":
            rotation = [r for r in bundle.fields if r.field == "nodal_rotation"]
            assert not rotation or all(
                r.availability[2] is False and r.components[2] is None for r in rotation
            )
    assert plan.solver.engine == ("native-plane-2d" if dimension(kind) == 2 else "native-shell-3d")


@pytest.mark.parametrize("kind", ["plane-stress", "plane-strain", "membrane"])
def test_r06_actual_source_cst_topology(cases, kind, tmp_path):
    registry = cases[0]
    model = imported(kind, triangle=True)
    if kind == "membrane":
        # Constant uniaxial patch on two CST cells, loads from boundary traction integral.
        value = document(kind, triangle=True)
        value["model"]["loads"] = [
            dict(id=i, patternId=1, target=f"node:{i}", values=[0.0005, 0, 0, 0, 0, 0])
            for i in (2, 3)
        ]
        model = import_document(json.dumps(value).encode(), source_profile(kind)).canonical_model
        expected = 1 / (E * T)
    else:
        expected = expected_tip(kind)[1]
    request = frontend_requests([model], registry, tmp_path / "cst.json")[0]
    bundle, _, _ = solve(registry, model, request)
    row = next(
        r for r in bundle.fields if r.field == "nodal_translation" and r.entity_id == "node:2"
    )
    assert row.components[0] == pytest.approx(expected, rel=2e-10)
    stress = [r for r in bundle.fields if r.field in ("plane_stress", "shell_surface_stress")]
    assert {r.point_index for r in stress} == {0}
    assert len(stress) == (4 if kind == "membrane" else 2)


@pytest.mark.parametrize("kind", ["plate-thin", "shell-thin", "shell-thick"])
@pytest.mark.parametrize("reversed_normal", [False, True])
def test_r06_pressure_global_resultant_and_independent_strip_tip(
    cases, kind, reversed_normal, tmp_path
):
    registry = cases[0]
    model = imported(kind, pressure=True, reversed_normal=reversed_normal)
    request = frontend_requests([model], registry, tmp_path / "pressure.json")[0]
    bundle, _, _ = solve(registry, model, request)
    # Unit square, p=1Pa. For MITC4, stationary independent strip energy
    # D*theta²/2 + S*(w+theta/2)²/2 + w/2 gives w=-1/(8D)-1/(2S).
    sign = 1 if reversed_normal else -1
    expected = sign * (
        1 / (8 * D) + (1 / (2 * ((5 / 6) * (E / 2) * T)) if kind == "shell-thick" else 0)
    )
    row = next(
        r for r in bundle.fields if r.field == "nodal_translation" and r.entity_id == "node:2"
    )
    assert row.components[2] == pytest.approx(expected, rel=2e-10)
    forces = [r for r in bundle.fields if r.field == "support_force"]
    moments = [r for r in bundle.fields if r.field == "support_moment"]
    assert sum(r.components[2] or 0 for r in forces) == pytest.approx(-sign, abs=1e-10)
    resultant_y = sum(r.components[1] or 0 for r in moments) + sum(
        (r.coordinates[2] * (r.components[0] or 0) - r.coordinates[0] * (r.components[2] or 0))
        for r in forces
    )
    assert resultant_y == pytest.approx(sign / 2, abs=1e-10)


@pytest.mark.parametrize(
    "change", ["global-pressure", "extra-pressure", "bad-axis", "bad-kind", "nodal-options"]
)
def test_r06_importer_rejects_ambiguous_surface_options(change):
    value = document("shell-thick", pressure=True)
    load = value["model"]["loads"][0]
    if change == "global-pressure":
        load["coordinateSystem"] = "global"
    elif change == "extra-pressure":
        load["values"][1] = 1
    elif change == "bad-axis":
        load["coordinateSystem"] = "screen"
    elif change == "bad-kind":
        load["kind"] = "guess"
    else:
        load["target"] = "node:2"
    result = import_document(json.dumps(value).encode(), source_profile("shell-thick"))
    assert result.canonical_model is None
    assert any(
        i.code == "SOURCE_LOAD_INVALID" and i.pointer.startswith("/model/loads/0")
        for i in result.issues
    )
