"""Run from backend with the installed package; no DB, job or result publication."""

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
    (root / "examples/canonical/cantilever.json").read_bytes()
)
request = PlanInput.model_validate_json(
    (root / "examples/plans/native-raw-request.json").read_bytes()
)
revision = UUID("00000000-0000-0000-0000-000000000009")
registry = production_registry(("native-2d",))
preview = Planner(registry).preview(model, revision, content_hash(model), request, ResourceLimits())
assert preview.plan is not None, preview.model_dump_json()
compiled = compile_model(
    model, CompileRequest(revision_id=revision, revision_hash=content_hash(model))
)
assert compiled.model is not None
adapter = require_frozen_adapter(preview.plan, compiled.model, registry).adapter
raw = adapter.solve(adapter.prepare(compiled.model, preview.plan), uuid4())
print(raw.model_dump_json())
