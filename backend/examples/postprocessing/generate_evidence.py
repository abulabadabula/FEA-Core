"""Actual native/Pynite common-plane normalization; no storage or HTTP publication."""

import json
from pathlib import Path
from uuid import UUID

from fea_backend.application.analysis_plans.planner import Planner, require_frozen_adapter
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import PlanInput, ResultManifest
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.results import PostprocessSettings
from fea_backend.domain.serialization import content_hash
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.verification import benchmark_model
from fea_backend.solvers.registry import production_registry

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
registry = production_registry(("native-2d", "pynite-3d"))
request = PlanInput.model_validate(
    dict(
        analysis=dict(
            kind="linear_static",
            case_ids=["case:1"],
            output_fields=[
                "nodal_translation",
                "nodal_rotation",
                "support_force",
                "support_moment",
                "member_force",
                "member_displacement",
            ],
            wall_time_seconds=120,
            memory_mib=512,
        ),
        settings=dict(postprocessing=PostprocessSettings()),
    )
)
(ROOT / "examples/plans/static-normalized-request.json").write_text(
    request.model_dump_json(indent=2) + "\n", encoding="utf-8"
)
observations = []
for engine in ("native-2d", "pynite-3d"):
    value = benchmark_model()
    if engine == "pynite-3d":
        value["dimension"] = 3
        value["coordinate_system"] = dict(plane="XYZ", up_axis="Z")
        value["materials"][0]["nu"] = 0.3
        value["sections"][0].update(kind="frame3d", Iy=1.5e-5, J=1.1e-5)
        value["elements"][0]["kind"] = "frame3d"
        value["supports"][0]["fixed_dofs"] += ["UZ", "RX", "RY"]
        value["supports"].append(dict(node_id="node:j", fixed_dofs=["UZ", "RX", "RY"]))
    model = CanonicalModel.model_validate(value)
    plan = (
        Planner(registry)
        .preview(model, UUID(int=11), content_hash(model), request, ResourceLimits())
        .plan
    )
    assert plan is not None and plan.solver.engine == engine
    compiled = compile_model(
        model, CompileRequest(revision_id=plan.revision_id, revision_hash=plan.revision_hash)
    ).model
    assert compiled is not None
    adapter = require_frozen_adapter(plan, compiled, registry).adapter
    raw = adapter.solve(adapter.prepare(compiled, plan), UUID(int=111))
    manifest = ResultManifest(
        result_id=UUID(int=211),
        revision_id=plan.revision_id,
        plan_id=plan.plan_id,
        attempt_id=raw.attempt_id,
        engine=engine,
        engine_version=plan.solver.engine_version,
        adapter_version=plan.solver.adapter_version,
        artifacts=(),
    )
    result = adapter.normalize_results(raw, manifest, model=compiled, plan=plan)
    assert result.quality == "passed", result.issues
    (HERE / (engine + ".normalized.json")).write_text(
        result.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    tip = next(
        f for f in result.fields if f.field == "nodal_translation" and f.entity_id == "node:j"
    )
    root = next(f for f in result.fields if f.field == "member_moment" and f.station == 0)
    expected = -1000 * 3**3 / (3 * 200e9 * 8.33e-6)
    observations.append(
        dict(
            engine=engine,
            tip_uy=tip.components[1],
            expected_tip_uy=expected,
            tip_absolute_error=abs(tip.components[1] - expected),
            root_section_Mz=root.components[2],
            expected_root_section_Mz=-3000,
            quality=result.quality,
            field_rows=len(result.fields),
            implementation_hash=result.normalization.implementation_hash,
            policy_hash=result.normalization.policy_hash,
            raw_checksum=result.normalization.raw_checksum,
        )
    )
(HERE / "cross-engine-baseline.json").write_text(
    json.dumps(observations, indent=2) + "\n", encoding="utf-8"
)
print(json.dumps(observations))
