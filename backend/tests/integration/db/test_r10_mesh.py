"""Actual PG/RLS, frozen mesh artifact, native CLI/isolated child and SDK queries."""

import json
import os
import subprocess
import sys
import time
from uuid import UUID, uuid4

import pytest

from fea_backend.domain.mesh import MeshBuildResult, MeshSettings
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.queries import ResultQuery
from fea_backend.preprocessing.importers import import_document
from fea_backend.sdk import FEAClient
from fea_backend.solvers.registry import production_registry
from tests.contracts.test_r06_surfaces import frontend_requests
from tests.contracts.test_r10_mesh import mesh_document
from tests.evidence import completion_evidence
from tests.integration.db.r05_support import submit
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_native_plans import revision_bytes
from tests.r06_cases import source_profile

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.fixture(scope="session")
def registry():
    return production_registry(("native-plane-2d", "native-shell-3d", "native-connected-3d"))


def source_model(kind):
    if kind == "wall-piers":
        from tests.r10_cases import wall_piers

        return CanonicalModel.model_validate(wall_piers())
    doc = mesh_document(kind)
    if kind == "mixed":
        doc["model"]["frames"][0]["stiffnessModifiers"] = dict(
            kind="frame", basis="R10 explicit synthetic boundary beam", axial=0.8
        )
    result = import_document(json.dumps(doc).encode(), source_profile(kind))
    assert result.canonical_model is not None, result.issues
    if kind == "mixed":
        value = result.canonical_model.model_dump(mode="json")
        value["nodes"].extend(
            [
                dict(id="node:5", coordinates=[0.0, 0.0, 1.0]),
                dict(id="node:6", coordinates=[1.0, 0.0, 1.0]),
            ]
        )
        floor = next(e for e in value["elements"] if e["kind"] == "surface")
        value["elements"].append(
            dict(
                floor, id="shell:2", node_ids=["node:1", "node:2", "node:6", "node:5"], openings=[]
            )
        )
        value["loads"].append(
            dict(
                id="wall-pressure",
                kind="normal_pressure",
                target_id="shell:2",
                pattern_id="pattern:1",
                coordinate_system="local",
                pressure=100.0,
            )
        )
        return CanonicalModel.model_validate(value)
    return result.canonical_model


def worker_environment(original, registry, app_url, queue_engine, *, engine=None):
    available = [item.capabilities.engine for item in registry.available()]
    assert engine is None or engine in available
    return {
        **os.environ,
        "FEA_DATABASE_URL": app_url,
        "FEA_WORKER_DATABASE_URL": queue_engine.url.render_as_string(hide_password=False),
        "FEA_SOLVER_ALLOWLIST": json.dumps([engine] if engine else available),
        "FEA_DATA_DIR": str(original.state.settings.data_dir),
        "FEA_ARTIFACT_BACKEND": "local",
        "FEA_QUEUE_POLICY": original.state.settings.queue_policy.model_dump_json(),
        "FEA_WORKER_PROCESSES": "1",
        "FEA_BLAS_THREADS": "1",
    }


def run_worker(environment):
    directory = completion_evidence("R10") / "worker-cli-logs"
    directory.mkdir(parents=True, exist_ok=True)
    name = uuid4().hex
    stdout = directory / (name + ".stdout")
    stderr = directory / (name + ".stderr")
    started = time.monotonic()
    timed_out = False
    command = [sys.executable, "-I", "-m", "fea_backend.workers", "--once"]
    with stdout.open("wb") as output, stderr.open("wb") as errors:
        run = subprocess.Popen(
            command,
            env=environment,
            stdout=output,
            stderr=errors,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        try:
            code = run.wait(timeout=45)
        except subprocess.TimeoutExpired:
            timed_out = True
            run.kill()
            run.wait(timeout=5)
            code = 124
    (directory / (name + ".json")).write_text(
        json.dumps(
            dict(
                command=command,
                engine_allowlist=json.loads(environment["FEA_SOLVER_ALLOWLIST"]),
                wall_limit_seconds=45,
                elapsed_seconds=time.monotonic() - started,
                timed_out=timed_out,
                exit_code=code,
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    assert not timed_out, "Actual Worker CLI process exceeded 45 seconds; retained " + name
    assert code == 0, stdout.read_text(encoding="utf-8") + stderr.read_text(encoding="utf-8")
    outcome = json.loads(stdout.read_text(encoding="utf-8"))
    assert outcome["status"] == "processed", outcome
    return outcome


@pytest.mark.parametrize(
    "kind,expected_engine",
    [
        ("plane-stress", "native-plane-2d"),
        ("shell-thick", "native-shell-3d"),
        ("mixed", "native-connected-3d"),
        ("wall-piers", "native-connected-3d"),
    ],
)
def test_real_cartesian_opening_plan_worker_original_results_and_authorization(
    http, pipeline, registry, tmp_path, admin_engine, app_url, queue_engine, kind, expected_engine
):
    client, headers, _, original = http
    model = source_model(kind)
    prefix, revision = save(http, pipeline, model.model_dump(mode="json"))
    before = revision_bytes(admin_engine, revision)
    settings = MeshSettings.model_validate(
        model.metadata.get("mesh_settings")
        or dict(generator="generate", generator_version="structured-cartesian/1", target_size_m=0.4)
    )
    endpoint = prefix + f"/revisions/{revision}"
    validated = client.post(
        endpoint + "/mesh-validation", headers=headers[0], json=settings.model_dump(mode="json")
    )
    assert validated.status_code == 200, validated.text
    preview = MeshBuildResult.model_validate(validated.json())
    assert preview.mesh is not None, preview.quality.issues
    published = client.post(
        endpoint + "/meshes", headers=headers[0], json=settings.model_dump(mode="json")
    )
    assert published.status_code == 201, published.text
    mesh = published.json()
    assert mesh["mesh_hash"] == preview.mesh.mesh_hash
    request = frontend_requests(
        [preview.mesh.generation.generated_model], registry, tmp_path / "request.json"
    )[0].model_dump(mode="json")
    request["settings"]["mesh"] = dict(
        artifact_id=mesh["artifact"]["artifact_id"], mesh_hash=mesh["mesh_hash"]
    )
    # A real prescribed support displacement remains compatible with the mesh-owned compiler.
    request["settings"]["compiler"] = preview.mesh.compiler_settings.model_dump(mode="json")
    if kind == "mixed":
        request["settings"]["compiler"]["prescribed_displacements"] = [
            dict(node_id="node:1", dof="UZ", value=0.0001)
        ]
    plan = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=request),
    )
    assert plan.status_code == 201, plan.text
    frozen = plan.json()["plan"]
    assert frozen["solver"]["engine"] == expected_engine
    submitted, _ = submit(http, prefix, frozen, "r10-" + kind)
    outcome = run_worker(
        worker_environment(original, registry, app_url, queue_engine, engine=expected_engine)
    )
    assert outcome["job_id"] == submitted.json()["job_id"]
    response = client.get(prefix + f"/analysis-jobs/{outcome['job_id']}", headers=headers[0])
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "succeeded", response.text
    project = pipeline[3][0].project_id
    token = headers[0]["Authorization"].removeprefix("Bearer ")
    with FEAClient("http://127.0.0.1", token, transport=client._transport) as sdk:
        overview = sdk.summary(project, job_id=UUID(outcome["job_id"]))
        assert overview.quality == "passed" and overview.provenance.plan_hash == frozen["plan_hash"]
        field = "plane_stress" if kind == "plane-stress" else "shell_surface_stress"
        face = next(e for e in model.elements if e.kind == "surface")
        rows = list(
            sdk.query_results(
                project,
                overview.result_id,
                ResultQuery(
                    field=field, entity_ids=(face.id,), mesh_hash=mesh["mesh_hash"], limit=200
                ),
            )
        )
        assert rows and all(
            r.entity_id == face.id and r.mesh_cell_id and r.analysis_entity_id for r in rows
        )
        extra_evidence = {}
        if kind == "wall-piers":
            pier_rows = list(
                sdk.query_results(
                    project,
                    overview.result_id,
                    ResultQuery(field="pier_force", mesh_hash=mesh["mesh_hash"], limit=200),
                )
            )
            assert {r.entity_id for r in pier_rows} == {"pier1", "pier2"}
            assert all(
                r.building_location and r.building_location.definition_id == r.entity_id
                for r in pier_rows
            )
            # Independent pressure resultant: upper wall 100N, lower cut includes both walls
            # minus a .4*.4m opening at z=.5m. Interface normals follow existing contract.
            bottom = {
                r.entity_id: r for r in pier_rows if r.building_location.interface == "bottom"
            }
            assert abs(bottom["pier1"].components[1]) == pytest.approx(184.0, abs=2e-6)
            assert abs(bottom["pier2"].components[1]) == pytest.approx(100.0, abs=2e-6)
            extra_evidence = dict(
                pier_rows=[r.model_dump(mode="json") for r in pier_rows],
                expected_bottom_force_abs_N={"pier1": 184.0, "pier2": 100.0},
                actual_bottom_force_abs_N={
                    key: abs(row.components[1]) for key, row in bottom.items()
                },
                maximum_pier_error_N=max(
                    abs(abs(bottom[key].components[1]) - expected)
                    for key, expected in (("pier1", 184.0), ("pier2", 100.0))
                ),
                absolute_tolerance_N=2e-6,
            )
        if kind == "mixed":
            member = next(e for e in model.elements if e.kind == "frame3d")
            members = list(
                sdk.query_results(
                    project,
                    overview.result_id,
                    ResultQuery(field="member_force", entity_ids=(member.id,), limit=200),
                )
            )
            assert members and all(
                r.entity_id == member.id and r.subelement_id and r.analysis_entity_id
                for r in members
            )
            assert min(r.station for r in members) == 0 and max(r.station for r in members) == 1
            wall_rows = list(
                sdk.query_results(
                    project,
                    overview.result_id,
                    ResultQuery(
                        field="shell_surface_stress",
                        entity_ids=("shell:2",),
                        mesh_hash=mesh["mesh_hash"],
                        limit=200,
                    ),
                )
            )
            assert wall_rows and all(
                r.coordinates[1] == 0 and r.local_axes[2] == (0.0, -1.0, 0.0) for r in wall_rows
            )
            reactions = list(
                sdk.query_results(
                    project,
                    overview.result_id,
                    ResultQuery(
                        field="support_force",
                        entity_ids=tuple(s.node_id for s in model.supports),
                        mesh_hash=mesh["mesh_hash"],
                        limit=200,
                    ),
                )
            )
            assert reactions and all(r.components[1] is not None for r in reactions)
            actual = sum(r.components[1] for r in reactions)
            assert actual == pytest.approx(-100.0, abs=2e-6)
            extra_evidence = dict(
                noncoplanar_wall_rows=[r.model_dump(mode="json") for r in wall_rows],
                expected_support_FY_N=-100.0,
                actual_support_FY_N=actual,
                force_error_N=abs(actual + 100.0),
                absolute_tolerance_N=2e-6,
            )
        assert (
            client.post(
                endpoint + "/mesh-validation",
                headers=headers[2],
                json=settings.model_dump(mode="json"),
            ).status_code
            == 404
        )
        assert (
            client.get(
                prefix + f"/artifacts/{mesh['artifact']['artifact_id']}", headers=headers[2]
            ).status_code
            == 404
        )
        assert revision_bytes(admin_engine, revision) == before
        out = completion_evidence("R10")
        out.mkdir(parents=True, exist_ok=True)
        (out / f"worker-{kind}.json").write_text(
            json.dumps(
                dict(
                    kind=kind,
                    engine=expected_engine,
                    worker_cli=outcome,
                    worker_engine_allowlist=[expected_engine],
                    plan=frozen,
                    mesh=mesh,
                    source_unchanged=True,
                    original_face=face.id,
                    field_rows=[r.model_dump(mode="json") for r in rows],
                    overview=overview.model_dump(mode="json"),
                    independent=extra_evidence,
                ),
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
