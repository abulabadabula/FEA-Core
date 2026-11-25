"""All computation below runs locally with fixed fixtures; never hosted credentials/SDKs."""

import hashlib
import io
import subprocess
import sys
import zipfile
from uuid import uuid4

import pytest

from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.domain.contracts import PlanInput
from fea_backend.domain.execution import ProcessLimits, SolveContext
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.solvers.native.connected3d.verification import floor_benchmark, wall_benchmark
from fea_backend.solvers.native.frame3d.verification import benchmark_model as frame
from fea_backend.solvers.native.shell.verification import benchmark_model as shell
from fea_backend.solvers.native.verification import benchmark_model as planar
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.cloud.artifact import runtime_wheel
from fea_backend.workers.cloud.policy import (
    FREE_PROFILE,
    STATIC_ENGINES,
    bounded_model,
    bounded_request,
    require_cloud_execution,
)
from fea_backend.workers.cloud.sandbox import bounded_context
from fea_backend.workers.cloud.sandbox_runner import unpack_runtime
from fea_backend.workers.runner.numerical import validate_output
from tests.contracts.test_cloud_runtime import free_compute_settings

SNAPSHOT = "snap_nVYeomt7fjUZ1mLNr1f7bxskS6W7"


def static_context(engine="native-2d", document=None):
    document = (
        document
        or {
            "native-2d": planar,
            "native-3d": frame,
            "native-shell-3d": shell,
            "native-connected-3d": floor_benchmark,
        }[engine]()
    )
    model = CanonicalModel.model_validate(document)
    fields = ["nodal_translation", "support_force", "nodal_rotation", "support_moment"]
    if engine == "native-2d" or any(e.kind == "frame3d" for e in model.elements):
        fields += ["member_force", "member_displacement"]
    if engine == "native-shell-3d" or any(e.kind == "surface" for e in model.elements):
        fields += [
            "shell_membrane_force",
            "shell_bending_moment",
            "shell_shear_force",
            "shell_surface_stress",
        ]
    if engine == "native-connected-3d":
        fields += ["constraint_force", "constraint_moment"]
    request = PlanInput.model_validate(
        {
            "analysis": {
                "kind": "linear_static",
                "case_ids": [model.load_cases[0].id],
                "output_fields": fields,
                "wall_time_seconds": 30,
                "memory_mib": 512,
            },
            "solver": {"mode": "auto", "allowed_engines": [engine]},
            "settings": {
                "postprocessing": {},
                "compiler": {
                    "shell_policy": "planar_surface_cartesian"
                    if any(e.kind == "surface" for e in model.elements)
                    else "reject",
                    "constraint_policy": "spatial_rigid_3d"
                    if engine == "native-connected-3d"
                    else "reject",
                },
            },
        }
    )
    request = bounded_request(model, request)
    preview = Planner(production_registry(STATIC_ENGINES, offline_receipt=True)).preview(
        model,
        uuid4(),
        content_hash(model),
        request,
        ResourceLimits(
            wall_time_seconds=30, memory_mib=512, max_dofs=300 if model.dimension == 2 else 6000
        ),
    )
    assert preview.plan is not None, preview
    return SolveContext(
        model=model,
        plan=preview.plan,
        attempt_id=uuid4(),
        result_id=uuid4(),
        limits=ProcessLimits(wall_seconds=30, cpu_seconds=30, memory_mib=512, output_bytes=1048576),
    )


def test_v2_exact_allowlist_and_existing_resource_caps(monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "production")
    values = {
        "cloud_compute_profile": FREE_PROFILE,
        "solver_allowlist": STATIC_ENGINES,
        "analysis_max_dofs": 6000,
    }
    require_cloud_execution(free_compute_settings(**values))
    for change in (
        {"analysis_max_dofs": 6001},
        {"analysis_memory_mib": 513},
        {"analysis_wall_time_seconds": 31},
        {"solver_allowlist": (*STATIC_ENGINES, "native-sparse-modal-unreviewed")},
        {"cloud_compute_profile": "unchecked"},
    ):
        with pytest.raises(ValueError, match="CONFIG_CLOUD_COST_LOCK"):
            free_compute_settings(**(values | change))


def test_node_and_element_caps_include_exact_boundary_and_effective_request():
    context = static_context("native-3d")
    model = context.model
    bounded_model(model.model_copy(update={"nodes": (model.nodes[0],) * 1000}))
    for change in ({"nodes": (model.nodes[0],) * 1001}, {"elements": (model.elements[0],) * 2001}):
        with pytest.raises(BackendError, match="1000 nodes"):
            bounded_model(model.model_copy(update=change))
    assert context.plan.execution.budgets.max_dofs == 6000
    assert (
        dict((v.name, v.value) for v in context.plan.execution.settings.solver_options)[
            "member_stations"
        ]
        == 3
    )
    assert context.plan.execution.settings.postprocessing.max_field_rows == 20000
    assert len(bounded_context(context)) <= 1048576


@pytest.mark.parametrize("engine", STATIC_ENGINES)
def test_exact_reviewed_wheel_solves_locally_without_install_or_network(tmp_path, engine):
    context = static_context(engine)
    data, fingerprint = runtime_wheel(SNAPSHOT)
    artifact = tmp_path / "runtime.whl"
    artifact.write_bytes(data)
    package = tmp_path / "package"
    unpack_runtime(artifact, fingerprint, package)
    frozen = tmp_path / "context.json"
    frozen.write_bytes(bounded_context(context))
    output = tmp_path / "output"
    output.mkdir()
    program = (
        "import os,runpy,sys;sys.path.insert(0,sys.argv[1]);"
        "os.environ['FEA_OFFLINE_VERIFICATION']='1';"
        "sys.argv=['local-child',sys.argv[2]];"
        "runpy.run_module('fea_backend.workers.child',run_name='__main__')"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", program, str(package), str(frozen)],
        cwd=output,
        capture_output=True,
        timeout=35,
    )
    assert result.returncode == 0, (
        (output / "outcome.json").read_text()
        if (output / "outcome.json").exists()
        else result.stderr.decode()
    )
    header = validate_output(context, output)
    assert header.quality == "passed"
    assert sum(path.stat().st_size for path in output.iterdir()) <= 1048576
    assert header.manifest.engine == engine


def test_connected_frame_wall_completes_with_independent_quality(tmp_path, monkeypatch):
    from fea_backend.workers.child import main

    context = static_context("native-connected-3d", wall_benchmark())
    frozen = tmp_path / "context.json"
    frozen.write_bytes(bounded_context(context))
    output = tmp_path / "output"
    output.mkdir()
    monkeypatch.setenv("FEA_OFFLINE_VERIFICATION", "1")
    monkeypatch.chdir(output)
    monkeypatch.setattr(sys, "argv", ["local-child", str(frozen)])
    assert main() == 0
    assert validate_output(context, output).quality == "passed"


def test_generated_shell_mesh_crosses_the_frozen_child_boundary_locally(tmp_path, monkeypatch):
    from fea_backend.domain.mesh import MeshRequest, MeshSettings
    from fea_backend.domain.mesh_binding import MeshSelection
    from fea_backend.preprocessing.meshing import build_mesh
    from fea_backend.workers.child import main
    from tests.numerical.meshing.test_binding import binding_for

    original = static_context("native-shell-3d")
    settings = MeshSettings(
        generator="generate",
        generator_version="structured-cartesian/1",
        target_size_m=0.5,
        max_nodes=1000,
        max_elements=2000,
    )
    built = build_mesh(
        MeshRequest(model=original.model, revision_id=original.plan.revision_id, settings=settings)
    )
    assert built.mesh is not None, built.quality
    mesh = built.mesh
    binding = binding_for(mesh)
    request = PlanInput(
        analysis=original.plan.request,
        settings=original.plan.execution.settings.model_copy(
            update={
                "mesh": MeshSelection(artifact_id=binding.artifact_id, mesh_hash=binding.mesh_hash),
                "compiler": mesh.compiler_settings,
            }
        ),
    )
    request = PlanInput.model_validate(request.model_dump())
    actual = mesh.generation.generated_model
    request = bounded_request(actual, request)
    preview = Planner(production_registry(STATIC_ENGINES, offline_receipt=True)).preview(
        actual,
        original.plan.revision_id,
        original.plan.revision_hash,
        request,
        ResourceLimits(wall_time_seconds=30, memory_mib=512, max_dofs=6000),
        mesh_binding=binding,
    )
    assert preview.plan is not None, preview
    context = original.model_copy(update={"mesh": mesh, "plan": preview.plan})
    frozen = tmp_path / "context.json"
    frozen.write_bytes(bounded_context(context))
    output = tmp_path / "output"
    output.mkdir()
    monkeypatch.setenv("FEA_OFFLINE_VERIFICATION", "1")
    monkeypatch.chdir(output)
    monkeypatch.setattr(sys, "argv", ["local-mesh-child", str(frozen)])
    assert main() == 0
    assert validate_output(context, output).quality == "passed"
    oversized = mesh.model_copy(
        update={
            "generation": mesh.generation.model_copy(
                update={
                    "generated_model": actual.model_copy(
                        update={"nodes": (actual.nodes[0],) * 1001}
                    ),
                }
            )
        }
    )
    with pytest.raises(BackendError, match="1000 nodes"):
        bounded_context(context.model_copy(update={"mesh": oversized}))


@pytest.mark.parametrize(
    "name",
    [
        "../escape.py",
        "/absolute.py",
        "fea_backend/../../escape.py",
        "C:/escape.py",
        "fea_backend\\escape.py",
    ],
)
def test_runtime_archive_rejects_path_traversal_before_extraction(tmp_path, name):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr(name, "untrusted")
    wheel = tmp_path / "runtime.whl"
    wheel.write_bytes(data.getvalue())
    target = tmp_path / "package"
    with pytest.raises(ValueError, match="PINNED_RUNTIME"):
        unpack_runtime(wheel, hashlib.sha256(data.getvalue()).hexdigest(), target)
    assert not target.exists()


def test_runtime_hash_and_dependency_snapshot_must_match_before_vm_allocation(tmp_path):
    data, fingerprint = runtime_wheel(SNAPSHOT)
    wheel = tmp_path / "runtime.whl"
    wheel.write_bytes(data + b"changed")
    with pytest.raises(ValueError, match="PINNED_RUNTIME"):
        unpack_runtime(wheel, fingerprint, tmp_path / "package")
    with pytest.raises(BackendError, match="artifact is invalid"):
        runtime_wheel("snap_unapproved")
