"""Actual frontend source -> native frozen plan -> shared certified results."""

import json
from uuid import UUID

import pytest

from fea_backend.application.analysis_plans.planner import Planner, require_frozen_adapter
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import PlanInput, ResultManifest
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.postprocessing.processor import normalize
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.preprocessing.importers import import_document
from fea_backend.solvers.registry import production_registry
from tests.r05_cases import IZ, A, E, L, document, source_profile, tip

OUTPUTS = (
    "nodal_translation",
    "nodal_rotation",
    "support_force",
    "support_moment",
    "member_force",
    "member_displacement",
)


@pytest.fixture(scope="module")
def registry():
    value = production_registry(("native-2d", "native-3d"))
    assert len(value.available()) == 2, value.excluded
    return value


def prepare(registry, dimension, *, roll=0, scenario="base", baseline=0):
    value = document(dimension, roll=roll, scenario=scenario)
    imported = import_document(json.dumps(value).encode(), source_profile(dimension))
    model = imported.canonical_model
    assert model is not None, imported.issues
    compiler = (
        dict(prescribed_displacements=[dict(node_id="node:1", dof="UY", value=baseline)])
        if baseline
        else {}
    )
    request = PlanInput.model_validate(
        dict(
            analysis=dict(
                kind="linear_static",
                case_ids=[c.id for c in model.load_cases + model.load_combinations],
                output_fields=OUTPUTS,
                wall_time_seconds=60,
                memory_mib=512,
            ),
            solver=dict(mode="auto", allowed_engines=[f"native-{dimension}d"]),
            settings=dict(compiler=compiler, postprocessing={}),
        )
    )
    preview = Planner(registry).preview(
        model, UUID(int=5), content_hash(model), request, ResourceLimits()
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
    return model, compiled, plan, adapter


def solve(registry, dimension, **kwargs):
    source, compiled, plan, adapter = prepare(registry, dimension, **kwargs)
    raw = adapter.solve(adapter.prepare(compiled, plan), UUID(int=51))
    bundle = normalize(
        raw,
        ResultManifest(
            result_id=UUID(int=52),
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
    assert (
        bundle.manifest.revision_id == plan.revision_id and bundle.manifest.plan_id == plan.plan_id
    )
    return source, raw, bundle


@pytest.mark.parametrize(
    "dimension,roll,baseline", [(2, 0, 0), (2, 0, 0.002), (3, 0, 0), (3, 37, 0), (3, 90, 0.002)]
)
def test_r05_imported_axes_moments_udl_selfweight_and_affine_combinations(
    registry, dimension, roll, baseline
):
    source, _, bundle = solve(registry, dimension, roll=roll, baseline=baseline)
    assert source.materials[0].E == E and source.sections[0].A == A
    for row in bundle.fields:
        if row.entity_id != "node:2" or row.field not in {"nodal_translation", "nodal_rotation"}:
            continue
        expected = tip(dimension, row.case_id, roll=roll, baseline=baseline)
        if row.field == "nodal_translation":
            indexes, part = ((0, 1) if dimension == 2 else (0, 1, 2)), expected[:3]
            assert row.unit == "m"
        else:
            indexes, part = ((2,) if dimension == 2 else (0, 1, 2)), expected[3:]
            assert row.unit == "rad"
        for index in indexes:
            assert row.components[index] == pytest.approx(part[index], rel=2e-10, abs=1e-13)
        if dimension == 2:
            for index in set(range(3)) - set(indexes):
                assert row.components[index] is None and row.availability[index] is False
    assert any(r.case_id == "combination:1" for r in bundle.fields)


@pytest.mark.parametrize("dimension", [2, 3])
def test_r05_releases_recover_internal_field_and_zero_end_moments(registry, dimension):
    _, _, bundle = solve(registry, dimension, scenario="release")
    mid = next(
        r
        for r in bundle.fields
        if r.field == "member_displacement"
        and r.entity_id == "frame:1"
        and r.station == pytest.approx(L / 2)
    )
    assert mid.components[1] == pytest.approx(
        -5 * 500 * L**4 / (384 * E * IZ), rel=2e-10, abs=1e-13
    )
    for row in bundle.fields:
        if row.field == "support_force":
            assert row.components[1] == pytest.approx(500 * L / 2, rel=2e-11, abs=1e-7)
        if row.field == "support_moment":
            assert row.components[2] == pytest.approx(0, abs=1e-7)


@pytest.mark.parametrize("dimension", [2, 3])
def test_r05_released_cantilever_mechanism_is_rejected(registry, dimension):
    _, compiled, plan, adapter = prepare(registry, dimension, scenario="mechanism")
    with pytest.raises(BackendError):
        adapter.solve(adapter.prepare(compiled, plan), UUID(int=53))


@pytest.mark.parametrize(
    "field,value",
    [("releasesI", ["RX"]), ("releasesJ", ["RZ", "RZ"]), ("massDensity", 0), ("massDensity", True)],
)
def test_r05_invalid_planar_release_or_density_has_source_pointer(field, value):
    source = document(2)
    source["frames"][0][field] = value
    imported = import_document(json.dumps(source).encode(), source_profile(2))
    assert imported.canonical_model is None
    assert imported.issues[0].pointer.startswith("/frames/0/" + field)


@pytest.mark.parametrize(
    "dimension,value,suffix",
    [(2, [0, -9.80665, 1], "/2"), (3, [0, 0], ""), (3, [0, True, 0], "/1")],
)
def test_r05_gravity_requires_explicit_finite_si_vector(dimension, value, suffix):
    source = document(dimension)
    (source if dimension == 2 else source["model"])["gravity"] = value
    imported = import_document(json.dumps(source).encode(), source_profile(dimension))
    assert imported.canonical_model is None
    assert imported.issues[0].pointer == ("" if dimension == 2 else "/model") + "/gravity" + suffix
