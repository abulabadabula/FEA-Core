"""Non-editable package: actual frozen Cartesian meshes, isolated children and packs."""

import hashlib
import json
import tempfile
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

import fea_backend
from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.application.result_queries.codec import read_file_rows
from fea_backend.domain.contracts import PlanInput
from fea_backend.domain.execution import ProcessLimits, SolveContext
from fea_backend.domain.mesh import MeshRequest
from fea_backend.domain.mesh_binding import FrozenMeshBinding
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.native_policy import imported_vendor_modules
from fea_backend.preprocessing.mesh_execution import mesh_elements
from fea_backend.preprocessing.meshing import build_mesh
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner.numerical import execute

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "examples/native-completion/R10"


@contextmanager
def retained_attempt():
    root = OUT / "installed-attempts"
    root.mkdir(exist_ok=True)
    # Retain actual input/raw/indexed output on both success and failure for this receipt.
    yield tempfile.mkdtemp(prefix="native-", dir=root)


installed = Path(fea_backend.__file__).resolve().parent
assert not installed.is_relative_to(ROOT / "src")
sources = {}
for source in sorted((ROOT / "src/fea_backend").rglob("*.py")):
    relative = source.relative_to(ROOT / "src/fea_backend")
    packaged = installed / relative
    assert packaged.read_bytes() == source.read_bytes(), relative
    sources[relative.as_posix()] = hashlib.sha256(packaged.read_bytes()).hexdigest()
registry = production_registry(("native-plane-2d", "native-shell-3d", "native-connected-3d"))
observations = []
for index, example in enumerate(
    json.loads((OUT / "installed-inputs.json").read_text(encoding="utf-8"))
):
    source = CanonicalModel.model_validate(example["model"])
    revision = UUID(int=10100 + index)
    settings = source.metadata.get("mesh_settings") or dict(
        generator="generate", generator_version="structured-cartesian/1", target_size_m=0.4
    )
    built = build_mesh(
        MeshRequest.model_validate(
            dict(model=source.model_dump(mode="json"), revision_id=revision, settings=settings)
        )
    )
    assert built.mesh is not None, built.quality.issues
    mesh = built.mesh
    assert mesh.generation is not None
    derived = mesh.generation.generated_model
    binding = FrozenMeshBinding(
        artifact_id=UUID(int=10200 + index),
        checksum=digest(mesh.model_dump_json().encode()),
        byte_length=len(mesh.model_dump_json().encode()),
        mesh_hash=mesh.mesh_hash,
        cache_key=mesh.cache_key,
        source_revision_hash=content_hash(source),
        analysis_model_hash=content_hash(derived),
        implementation_hash=mesh.implementation_hash,
        generator_version=mesh.generator_version,
        elements=mesh_elements(mesh),
    )
    fields = ["nodal_translation", "support_force"]
    engine = (
        "native-plane-2d"
        if source.dimension == 2
        else "native-connected-3d"
        if source.building
        else "native-shell-3d"
    )
    if source.dimension == 2:
        fields.extend(["plane_stress", "plane_strain"])
    else:
        fields.extend(
            [
                "nodal_rotation",
                "support_moment",
                "shell_membrane_force",
                "shell_bending_moment",
                "shell_shear_force",
                "shell_surface_stress",
            ]
        )
        if source.building:
            fields.extend(
                [
                    "constraint_force",
                    "constraint_moment",
                    "story_translation",
                    "story_rotation",
                    "story_drift",
                    "story_drift_ratio",
                    "story_max_drift_ratio",
                    "story_force",
                    "story_moment",
                    "pier_force",
                    "pier_moment",
                ]
            )
        if any(e.kind == "frame3d" for e in source.elements):
            fields.extend(["member_force", "member_displacement"])
    requested = PlanInput.model_validate(
        dict(
            analysis=dict(
                kind="linear_static",
                case_ids=[source.load_cases[0].id],
                output_fields=fields,
                wall_time_seconds=60,
                memory_mib=512,
            ),
            solver=dict(mode="auto", allowed_engines=[engine]),
            settings=dict(
                postprocessing={},
                compiler=mesh.compiler_settings.model_dump(mode="json"),
                mesh=dict(artifact_id=str(binding.artifact_id), mesh_hash=mesh.mesh_hash),
            ),
        )
    )
    preview = Planner(registry).preview(
        derived, revision, content_hash(source), requested, ResourceLimits(), mesh_binding=binding
    )
    assert preview.plan is not None, preview
    context = SolveContext(
        model=source,
        mesh=mesh,
        plan=preview.plan,
        attempt_id=UUID(int=10300 + index),
        result_id=UUID(int=10400 + index),
        limits=ProcessLimits(wall_seconds=30.0, cpu_seconds=25.0, memory_mib=256),
    )
    with retained_attempt() as directory:
        work = Path(directory) / "attempt"
        header, measurements = execute(context, work)
        assert header.quality == "passed" and measurements.error_code is None, measurements
        assert header.normalization and header.normalization.mesh == binding
        rows = list(
            read_file_rows(work / "output/fields.bin", header.fields_index, header.field_rows)
        )
        surfaces = {e.id for e in source.elements if e.kind == "surface"}
        surface_rows = [r for r in rows if r.location == "integration_point"]
        assert surface_rows and all(
            r.entity_id in surfaces and r.mesh_cell_id and r.analysis_entity_id
            for r in surface_rows
        )
        pier_expected = {}
        if source.building:
            bottoms = {
                r.entity_id: r
                for r in rows
                if r.field == "pier_force"
                and r.building_location is not None
                and r.building_location.interface == "bottom"
            }
            for pier, expected in (("pier1", 184.0), ("pier2", 100.0)):
                actual = abs(bottoms[pier].components[1])
                assert abs(actual - expected) < 2e-6
                pier_expected[pier] = dict(
                    expected_N=expected, actual_N=actual, error_N=abs(actual - expected)
                )
        observations.append(
            dict(
                kind=example["kind"],
                engine=engine,
                mesh_hash=mesh.mesh_hash,
                nodes=len(mesh.nodes),
                elements=len(mesh.elements),
                field_rows=header.field_rows,
                indexed=header.fields_encoding,
                measurements=measurements.model_dump(mode="json"),
                pier_resultants=pier_expected,
            )
        )
assert not imported_vendor_modules()
receipt = dict(
    status="passed",
    installed_root=str(installed),
    source_sha256=sources,
    observations=observations,
    vendor_modules_imported=[],
)
(OUT / "installed-r10.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
print(
    json.dumps(
        dict(
            status="passed",
            source_files=len(sources),
            cases=len(observations),
            engines=sorted({v["engine"] for v in observations}),
            vendor_modules_imported=[],
        )
    )
)
