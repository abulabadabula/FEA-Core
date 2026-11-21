"""Regenerate synthetic SI examples and actual pinned-engine evidence from backend/."""

import json
import math
from pathlib import Path
from uuid import UUID

from fea_backend.application.analysis_plans.planner import Planner, require_frozen_adapter
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import PlanInput
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.pynite_adapter.adapter import PyniteAdapter
from fea_backend.solvers.pynite_adapter.verification import benchmark_model, verification_report
from fea_backend.solvers.registry import production_registry

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = Path(__file__).resolve().parent
REVISION, ATTEMPT = UUID(int=10), UUID(int=110)


def write_model(name, value):
    model = CanonicalModel.model_validate(value)
    (ROOT / "examples/canonical" / name).write_text(
        model.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    return model


def main():
    baseline = write_model("frame3d-cantilever.json", benchmark_model())
    rotated = benchmark_model()
    rotated["elements"][0]["rotation"] = math.pi / 5
    write_model("frame3d-rotated.json", rotated)
    released = benchmark_model()
    released["elements"][0].update(releases_i=["RY", "RZ"], releases_j=["RY", "RZ"])
    released["supports"].append(
        dict(node_id="node:j", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"])
    )
    released["loads"] = [
        dict(
            id="udl:1",
            kind="uniform_frame",
            pattern_id="pattern:1",
            target_id="member:1",
            coordinate_system="global",
            value=[0, -5000, -3000],
        )
    ]
    write_model("frame3d-released-udl.json", released)
    mechanism = benchmark_model()
    mechanism["elements"][0]["releases_i"] = ["RZ"]
    write_model("frame3d-mechanism.json", mechanism)
    request = PlanInput.model_validate(
        dict(
            analysis=dict(
                kind="linear_static",
                case_ids=["case:1"],
                wall_time_seconds=120,
                memory_mib=2048,
                output_fields=[
                    "nodal_translation",
                    "nodal_rotation",
                    "support_force",
                    "support_moment",
                    "member_force",
                    "member_displacement",
                ],
            ),
            solver=dict(
                mode="explicit",
                engine="pynite-3d",
                engine_version="3.2.0",
                adapter_version="pynite-adapter/1",
            ),
            settings=dict(solver_options=[dict(name="member_stations", value=11)]),
        )
    )
    (ROOT / "examples/plans/pynite-raw-request.json").write_text(
        request.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    report = verification_report(PyniteAdapter())
    (OUTPUT / "analytic-acceptance.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    registry = production_registry(("pynite-3d",))
    plan = (
        Planner(registry)
        .preview(baseline, REVISION, content_hash(baseline), request, ResourceLimits())
        .plan
    )
    assert plan is not None
    compiled = compile_model(
        baseline, CompileRequest(revision_id=REVISION, revision_hash=content_hash(baseline))
    ).model
    assert compiled is not None
    adapter = require_frozen_adapter(plan, compiled, registry).adapter
    raw = adapter.solve(adapter.prepare(compiled, plan), ATTEMPT)
    (OUTPUT / "cantilever.raw.json").write_text(
        raw.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            dict(
                observations=len(report["observations"]),
                schema=raw.spatial_data.schema_version,
                quality_certified=False,
            )
        )
    )


if __name__ == "__main__":
    main()
