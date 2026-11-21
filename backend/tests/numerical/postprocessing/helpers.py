from copy import deepcopy
from uuid import UUID

from fea_backend.application.analysis_plans.planner import Planner, require_frozen_adapter
from fea_backend.domain.compilation import CompileRequest, CompileSettings
from fea_backend.domain.contracts import PlanInput, ResultManifest
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.results import PostprocessSettings
from fea_backend.domain.serialization import content_hash
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.verification import benchmark_model

ALL = (
    "nodal_translation",
    "nodal_rotation",
    "support_force",
    "support_moment",
    "member_force",
    "member_displacement",
)


def spatial(document):
    value = deepcopy(document)
    value["dimension"] = 3
    value["coordinate_system"] = dict(plane="XYZ", up_axis="Z")
    value["materials"][0]["nu"] = 0.3
    for section in value["sections"]:
        assert section["kind"] == "frame2d"
        section.update(kind="frame3d", Iy=1.5e-5, J=1.1e-5)
    for element in value["elements"]:
        element["kind"] = "frame3d"
    supports = {s["node_id"]: s for s in value["supports"]}
    for node in value["nodes"]:
        entry = supports.setdefault(node["id"], dict(node_id=node["id"], fixed_dofs=[]))
        entry["fixed_dofs"] += ["UZ", "RX", "RY"]
    value["supports"] = list(supports.values())
    return value


def planned(
    registry,
    document=None,
    *,
    engine="native-2d",
    policy=None,
    outputs=ALL,
    compile_settings=None,
    stations=3,
):
    canonical = CanonicalModel.model_validate(document or benchmark_model())
    request = PlanInput.model_validate(
        dict(
            analysis=dict(
                kind="linear_static",
                case_ids=tuple(
                    sorted(c.id for c in canonical.load_cases + canonical.load_combinations)
                ),
                output_fields=outputs,
                wall_time_seconds=60,
                memory_mib=512,
            ),
            solver=dict(mode="auto", allowed_engines=[engine]),
            settings=dict(
                compiler=compile_settings or CompileSettings(),
                solver_options=[dict(name="member_stations", value=stations)],
                postprocessing=policy or PostprocessSettings(),
            ),
        )
    )
    preview = Planner(registry).preview(
        canonical, UUID(int=11), content_hash(canonical), request, ResourceLimits()
    )
    assert preview.plan is not None, preview
    plan = preview.plan
    model = compile_model(
        canonical,
        CompileRequest(
            revision_id=plan.revision_id,
            revision_hash=plan.revision_hash,
            settings=plan.execution.settings.compiler,
        ),
    ).model
    assert model is not None
    adapter = require_frozen_adapter(plan, model, registry).adapter
    raw = adapter.solve(adapter.prepare(model, plan), UUID(int=111))
    manifest = ResultManifest(
        result_id=UUID(int=211),
        revision_id=plan.revision_id,
        plan_id=plan.plan_id,
        attempt_id=raw.attempt_id,
        engine=plan.solver.engine,
        engine_version=plan.solver.engine_version,
        adapter_version=plan.solver.adapter_version,
        artifacts=(),
    )
    return raw, manifest, model, plan


def point(bundle, field, *, entity="member:1", case="case:1", station=None):
    return next(
        r
        for r in bundle.fields
        if r.field == field
        and r.entity_id == entity
        and r.case_id == case
        and (station is None or abs(r.station - station) < 1e-10)
    )
