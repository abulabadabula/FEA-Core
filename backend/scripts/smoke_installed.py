"""Offline non-editable wheel check. Run through isolated uv, never the source venv."""

import io
import json
import os
import subprocess
import sys
import tempfile
from importlib.metadata import distribution
from pathlib import Path
from uuid import UUID

from alembic.script import ScriptDirectory

import fea_backend
from fea_backend.api.app import create_app
from fea_backend.application.analysis_plans.planner import Planner, require_frozen_adapter
from fea_backend.config import Settings
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.connections import ConnectionCheckRequest
from fea_backend.domain.contracts import PlanInput, ResultManifest
from fea_backend.domain.execution import ProcessLimits, SolveContext
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.results import PostprocessSettings
from fea_backend.domain.serialization import content_hash
from fea_backend.infrastructure.artifacts.local import LocalArtifactStore
from fea_backend.infrastructure.db.migrate import migration_config
from fea_backend.native_policy import imported_vendor_modules
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.preprocessing.connections import inspect_connections
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner.numerical import execute

ROOT = Path(__file__).resolve().parents[1]
source = ROOT / "src/fea_backend"
installed = Path(fea_backend.__file__).resolve().parent
assert installed != source.resolve(), "Editable/source import is not an installation check"


packaged_config = migration_config()
assert Path(packaged_config.get_main_option("script_location")).is_relative_to(installed)
assert ScriptDirectory.from_config(packaged_config).get_current_head() == "0012_result_exports"
paths = sorted(source.rglob("*.py"))
for path in paths:
    assert path.read_bytes() == (installed / path.relative_to(source)).read_bytes(), path.name
files = distribution("fea-backend").files
assert files is not None and not any(str(f).startswith("tests/") for f in files)
model = CanonicalModel.model_validate_json(
    (ROOT / "examples/canonical/cantilever.json").read_bytes()
)
revision = UUID("00000000-0000-0000-0000-000000000008")
connections = inspect_connections(ConnectionCheckRequest(model=model, revision_id=revision))
assert connections.complete and connections.revision_hash == content_hash(model)
assert len(connections.catalog.profiles) == 14
assert not connections.analysis_ready and not connections.stability_checked
compiled = compile_model(
    model, CompileRequest(revision_id=revision, revision_hash=content_hash(model))
)
assert compiled.model is not None and len(compiled.model.dof_map.entries) == 6
request = PlanInput.model_validate_json((ROOT / "examples/plans/plan-request.json").read_bytes())
request = request.model_copy(
    update={
        "settings": request.settings.model_copy(update={"postprocessing": PostprocessSettings()})
    }
)
report = Planner(production_registry()).preview(
    model,
    revision,
    content_hash(model),
    request,
    ResourceLimits(),
)
assert report.plan is None and report.code == "SOLVER_CAPABILITY_UNSUPPORTED"
native_registry = production_registry(("native-2d",))
native_preview = Planner(native_registry).preview(
    model, revision, content_hash(model), request, ResourceLimits()
)
assert native_preview.plan is not None
adapter = require_frozen_adapter(native_preview.plan, compiled.model, native_registry).adapter
native_raw = adapter.solve(adapter.prepare(compiled.model, native_preview.plan), UUID(int=9))
assert native_raw.native_data is not None and not native_raw.native_data.quality_certified
native_bundle = adapter.normalize_results(
    native_raw,
    ResultManifest(
        result_id=UUID(int=209),
        revision_id=revision,
        plan_id=native_preview.plan.plan_id,
        attempt_id=native_raw.attempt_id,
        engine=native_preview.plan.solver.engine,
        engine_version=native_preview.plan.solver.engine_version,
        adapter_version=native_preview.plan.solver.adapter_version,
        artifacts=(),
    ),
    model=compiled.model,
    plan=native_preview.plan,
)
assert native_bundle.quality == "passed"
with tempfile.TemporaryDirectory(prefix="fea-installed-artifact-") as directory:
    store = LocalArtifactStore(Path(directory) / "private")
    key = "/".join(UUID(int=n).hex for n in (1, 2, 3, 4)) + ".bin"
    stored = store.put_new(key, io.BytesIO(b"installed immutable artifact"))
    assert store.head(key) == stored
    with store.open_range(key, offset=10, length=9, expected=stored) as chunks:
        assert b"".join(chunks) == b"immutable"
    store.delete(key)
tip = next(f for f in native_raw.fields if f.entity_id == "node:2")
expected = -1000 * 3**3 / (3 * 200e9 * 8.33e-6)
assert abs(tip.components[1] - expected) <= abs(expected) * 2e-11
isolated_child = False
if os.name == "nt":
    with tempfile.TemporaryDirectory() as work:
        context = SolveContext(
            model=model,
            plan=native_preview.plan,
            attempt_id=UUID(int=109),
            result_id=UUID(int=309),
            limits=ProcessLimits(wall_seconds=30.0, cpu_seconds=25.0, memory_mib=256),
        )
        header, measurements = execute(context, Path(work) / "attempt")
        assert header.quality == "passed" and measurements.error_code is None
        assert header.manifest.attempt_id == context.attempt_id
        isolated_child = True
spatial_tip = None
spatial_model = CanonicalModel.model_validate(benchmark_model())
spatial_compiled = compile_model(
    spatial_model,
    CompileRequest(revision_id=revision, revision_hash=content_hash(spatial_model)),
).model
spatial_registry = production_registry(("native-3d",))
spatial_plan = (
    Planner(spatial_registry)
    .preview(spatial_model, revision, content_hash(spatial_model), request, ResourceLimits())
    .plan
)
assert spatial_plan is not None and spatial_compiled is not None
spatial_adapter = require_frozen_adapter(spatial_plan, spatial_compiled, spatial_registry).adapter
spatial_raw = spatial_adapter.solve(
    spatial_adapter.prepare(spatial_compiled, spatial_plan), UUID(int=10)
).spatial_data
assert spatial_raw is not None and not spatial_raw.quality_certified
spatial_tip = spatial_raw.cases[0].displacements[7]
assert abs(spatial_tip + 0.005625) < 1e-13
if os.name == "nt":
    with tempfile.TemporaryDirectory() as work:
        context = SolveContext(
            model=spatial_model,
            plan=spatial_plan,
            attempt_id=UUID(int=110),
            result_id=UUID(int=310),
            limits=ProcessLimits(wall_seconds=30.0, cpu_seconds=25.0, memory_mib=256),
        )
        header, measurements = execute(context, Path(work) / "attempt")
        assert header.quality == "passed" and measurements.error_code is None
        assert header.manifest.engine == "native-3d"
assert not imported_vendor_modules()
cli_observations = []
for engine, filename, entity, inertia in (
    ("native-2d", "cantilever", "node:2", 8.33e-6),
    ("native-3d", "frame3d-cantilever", "node:j", 8e-6),
):
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-m",
            "fea_backend.cli",
            "solve-model",
            str(ROOT / f"examples/canonical/{filename}.json"),
            "--engine",
            engine,
            "--request",
            str(ROOT / "examples/plans/static-normalized-request.json"),
            "--revision-id",
            str(revision),
            "--normalize",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    bundle = json.loads(result.stdout)
    assert bundle["quality"] == "passed" and bundle["manifest"]["engine"] == engine
    row = next(
        row
        for row in bundle["fields"]
        if row["field"] == "nodal_translation" and row["entity_id"] == entity
    )
    expected = -1000 * 3**3 / (3 * 200e9 * inertia)
    assert abs(row["components"][1] - expected) < 1e-12
    cli_observations.append(
        {"engine": engine, "tip_uy": row["components"][1], "expected_tip_uy": expected}
    )
schema = create_app(Settings(database_url=None)).openapi()
assert "/api/v1/projects/{project_id}/capabilities" in schema["paths"]
assert (
    "/api/v1/projects/{project_id}/revisions/{revision_id}/analysis-plan-preview" in schema["paths"]
)
for suffix in (
    "/analysis-plans",
    "/analysis-jobs",
    "/analysis-jobs/{job_id}/events",
    "/results/{result_id}/queries",
    "/artifacts/{artifact_id}/download",
):
    assert "/api/v1/projects/{project_id}" + suffix in schema["paths"]
assert (
    "text/event-stream"
    in schema["paths"]["/api/v1/projects/{project_id}/analysis-jobs/{job_id}/events"]["get"][
        "responses"
    ]["200"]["content"]
)
print(
    json.dumps(
        {
            "installed_sources_equal": len(paths),
            "source_connection_check_without_optional_vendor_imports": True,
            "packaged_migration_head": "0012_result_exports",
            "packaged_migrations_without_checkout": True,
            "compiled_dofs": 6,
            "production_plan_code": report.code,
            "test_adapters_packaged": False,
            "native_result_stage": native_raw.native_data.result_stage,
            "native_tip_uy": tip.components[1],
            "native_normalized_quality": native_bundle.quality,
            "local_artifact_roundtrip": True,
            "isolated_native_child": isolated_child,
            "http_paths": len(schema["paths"]),
            "authenticated_job_result_stream_contracts": True,
            "spatial_tip_uy": spatial_tip,
            "vendor_modules_imported": imported_vendor_modules(),
            "installed_cli": cli_observations,
        }
    )
)
