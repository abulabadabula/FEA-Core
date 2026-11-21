"""Offline real-engine raw solve; no database, HTTP job or result certification."""

from pathlib import Path
from uuid import UUID, uuid4

from fea_backend.application.analysis_plans.planner import Planner, require_frozen_adapter
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import PlanInput
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.registry import production_registry

root = Path(__file__).resolve().parents[2]
model = CanonicalModel.model_validate_json(
    (root / "examples/canonical/frame3d-cantilever.json").read_bytes()
)
request = PlanInput.model_validate_json(
    (root / "examples/plans/pynite-raw-request.json").read_bytes()
)
revision = UUID(int=10)
registry = production_registry(("pynite-3d",))
plan = (
    Planner(registry).preview(model, revision, content_hash(model), request, ResourceLimits()).plan
)
assert plan is not None
compiled = compile_model(
    model, CompileRequest(revision_id=revision, revision_hash=content_hash(model))
).model
assert compiled is not None
adapter = require_frozen_adapter(plan, compiled, registry).adapter
print(adapter.solve(adapter.prepare(compiled, plan), uuid4()).model_dump_json())
