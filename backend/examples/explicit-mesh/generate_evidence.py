"""Actual installed explicit-mesh CLI samples and scoped database acceptance."""

import argparse
import hashlib
import json
import math
import re
import runpy
import subprocess
from pathlib import Path
from uuid import UUID
from xml.etree import ElementTree

from fea_backend.domain.mesh import MeshBuildResult, MeshRequest
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.plane import PlaneSolveRequest, PlaneSolveResult
from fea_backend.postprocessing.plane import checker_hash
from fea_backend.postprocessing.version import implementation_hash as post_hash
from fea_backend.preprocessing.meshing import implementation_hash as mesh_pin
from fea_backend.solvers.native.plane import implementation_hash as solver_hash
from fea_backend.solvers.native.plane_mixed_verification import benchmark_mixed
from fea_backend.solvers.native.plane_verification import benchmark_model

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
HELPERS = runpy.run_path(str(ROOT / "examples/plane-freezing/generate_evidence.py"))
digest, junit, node_receipt = (HELPERS[k] for k in ("digest", "junit", "node_receipt"))


def save(name, value):
    (HERE / name).write_text(
        json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def samples(runtime):
    observed = []
    cases = [(t, m, "") for t in ("cst", "q4") for m in ("plane-stress", "plane-strain")]
    cases += [("q4", "plane-stress", "frame2d"), ("q4", "plane-strain", "truss2d")]
    for topology, mode, kind in cases:
        name = f"{topology}-{mode}-{kind or 'pure'}"
        value = benchmark_mixed(topology, mode, kind) if kind else benchmark_model(topology, mode)
        request = MeshRequest(model=CanonicalModel.model_validate(value), revision_id=UUID(int=21))
        request_path = HERE / f"{name}.mesh-request.json"
        save(request_path.name, request.model_dump(mode="json"))
        result = MeshBuildResult.model_validate_json(
            subprocess.check_output(
                [str(runtime), "-I", "-m", "fea_backend.cli", "mesh-check", str(request_path)],
                cwd=ROOT,
            )
        )
        mesh = result.mesh
        assert mesh and result.quality.passed
        assert not result.quality.analysis_ready and not result.quality.stability_checked
        assert len(mesh.elements) == (2 if topology == "cst" else 1) + bool(kind)
        assert len(mesh.render_facets) == 2 and len(mesh.render_members) == bool(kind)
        save(f"{name}.mesh-result.json", result.model_dump(mode="json"))
        solve = PlaneSolveRequest(
            model=request.model, revision_id=request.revision_id, compiler=mesh.compiler_settings
        )
        solve_path = HERE / f"{name}.solve-request.json"
        save(solve_path.name, solve.model_dump(mode="json"))
        numeric = PlaneSolveResult.model_validate_json(
            subprocess.check_output(
                [str(runtime), "-I", "-m", "fea_backend.cli", "plane-solve", str(solve_path)],
                cwd=ROOT,
            )
        )
        assert numeric.compiled_hash == mesh.compiled_hash
        assert {e.entity_id for e in numeric.plane_elements} <= {e.source_id for e in mesh.elements}
        points = [p for element in numeric.plane_elements for p in element.points]
        assert points and all(
            math.isclose(p.stress[0], 1200, abs_tol=1e-7)
            and math.isclose(p.sigma_zz, 360 if mode == "plane-strain" else 0, abs_tol=1e-7)
            for p in points
        )
        save(f"{name}.solve-result.json", numeric.model_dump(mode="json"))
        observed.append(
            dict(
                name=name,
                mesh_hash=mesh.mesh_hash,
                cache_key=mesh.cache_key,
                compiled_hash=mesh.compiled_hash,
                nodes=len(mesh.nodes),
                elements=len(mesh.elements),
                render_facets=len(mesh.render_facets),
                render_members=len(mesh.render_members),
                mesh_request_checksum=digest(request_path),
                mesh_result_checksum=digest(HERE / f"{name}.mesh-result.json"),
                solve_request_checksum=digest(solve_path),
                solve_result_checksum=digest(HERE / f"{name}.solve-result.json"),
                execution="actual isolated installed mesh-check and plane-solve CLI",
                database_published=False,
                mesh_consumed_by_plan=False,
            )
        )
    return observed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime-python", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--pytest-dir", type=Path, required=True)
    args = parser.parse_args()
    run = args.run_dir.resolve()
    assert run.parent == (ROOT / ".pg-test").resolve()
    runtime = json.loads((run / "result.json").read_text("utf-8"))
    assert runtime["exit_code"] == 0 and not runtime["timed_out"] and runtime["stopped_after_tests"]
    assert runtime["database_data_cleanup"] == "removed_after_success"
    assert not runtime["database_data_retained"] and not (run / "data").exists()
    ordinary = junit(ROOT / ".pytest_cache/m21-ordinary.xml")
    database = junit(run / "pytest.xml")
    focused = junit(ROOT / ".pytest_cache/m21-focused.xml")
    assert ordinary["tests"] == 998 and database["tests"] == 48 and focused["tests"] == 43
    assert (
        len([c for c in ordinary["cases"] if c["class_name"].endswith("meshing.test_explicit")])
        == 43
    )
    assert len([c for c in database["cases"] if c["class_name"].endswith("test_meshing")]) == 8
    selection = re.search(
        r"collected (\d+) items / (\d+) deselected / (\d+) selected",
        (run / "pytest.log").read_text("utf-8"),
    )
    assert selection and tuple(map(int, selection.groups())) == (278, 230, 48)
    records = [json.loads(p.read_text("utf-8")) for p in args.pytest_dir.rglob("mesh-*.json")]
    assert len(records) == 4 and len({(r["topology"], r["mode"], r["kind"]) for r in records}) == 4
    assert all(
        all(
            r[key]
            for key in (
                "quality",
                "sdk_asgi",
                "immutable_revision_unchanged",
                "foreign_tenant_rejected",
                "validation_read_only",
                "duplicate_publish_same_content",
                "matching_numerical_mapping",
            )
        )
        and r["child_exit_code"] == 0
        and not r["mesh_consumed_by_plan"]
        for r in records
    )
    installed = {
        name: json.loads((ROOT / f".pytest_cache/m21-installed-{name}.json").read_text("utf-8-sig"))
        for name in ("base", "full")
    }
    sources = sorted((ROOT / "src/fea_backend").rglob("*.py"))
    assert len(sources) == 173 and all(
        v["installed_sources_equal"] == len(sources)
        and v["isolated_native_child"]
        and v["packaged_migrations_without_checkout"]
        for v in installed.values()
    )
    tree = hashlib.sha256()
    for path in sources:
        tree.update(
            path.relative_to(ROOT / "src/fea_backend").as_posix().encode()
            + b"\0"
            + path.read_bytes()
            + b"\0"
        )
    initial_run = ROOT / ".pg-test/run-1896f8e65fc74796a0dad4a5db08a916"
    initial = json.loads((initial_run / "result.json").read_text("utf-8"))
    assert (
        initial["exit_code"] != 0
        and initial["stopped_after_tests"]
        and initial["database_data_retained"]
    )
    initial_cases = list(
        ElementTree.parse(ROOT / ".pytest_cache/m21-ordinary-initial.xml").iter("testcase")
    )
    initial_failed = [c.attrib["name"] for c in initial_cases if c.find("failure") is not None]
    assert len(initial_cases) == 998 and len(initial_failed) == 4
    for target in ("windows", "linux"):
        assert "Success: no issues found in 173 source files" in (
            ROOT / f".pytest_cache/m21-mypy-{target}.log"
        ).read_text("utf-8-sig")
    assert "All checks passed!" in (ROOT / ".pytest_cache/m21-ruff.log").read_text("utf-8-sig")
    assert "already formatted" in (ROOT / ".pytest_cache/m21-format.log").read_text("utf-8-sig")
    web_contracts = ROOT.parent / "frontend/src/lib/backend/contracts.ts"
    assert len(re.findall(r"^export type ", web_contracts.read_text("utf-8"), re.M)) == 184
    build = ROOT / ".pytest_cache/m21-build.log"
    assert "built in" in build.read_text("utf-8-sig")
    old = json.loads((ROOT / "examples/plane-derived/acceptance.json").read_text("utf-8"))
    pins = dict(
        solver_implementation_hash=solver_hash(),
        checker_implementation_hash=checker_hash(),
        shared_postprocessor_hash=post_hash(),
        pynite_engine_hash=digest(ROOT / "src/fea_backend/solvers/pynite_adapter/engine.py"),
    )
    assert all(old[key] == value for key, value in pins.items())
    save(
        "acceptance.json",
        dict(
            substage="M21 explicit planar mesh validation, mappings and private inputs",
            module_status="PARTIAL",
            substage_status="READY_FOR_REVIEW",
            ordinary=ordinary,
            focused=focused,
            postgres=dict(
                **database,
                collected=278,
                selected=48,
                deselected=230,
                browser_cases_not_collected=2,
                full_database_suite=False,
                browser_run=False,
                scope=(
                    "mesh, M12 artifacts, M07 preprocessing, pure plane publication "
                    "and all existing Worker cases"
                ),
            ),
            postgres_run=run.relative_to(ROOT).as_posix(),
            postgres_receipt_checksum=digest(run / "result.json"),
            successful_database_data_removed=True,
            initial_failed_postgres=dict(
                run=initial_run.relative_to(ROOT).as_posix(),
                receipt_checksum=digest(initial_run / "result.json"),
                tests=8,
                passed=7,
                failed=1,
                stopped=True,
                data_retained=True,
                reason=(
                    "revoked staged artifact hidden by RLS: corrected test from 403 to 404; "
                    "no product authorization change"
                ),
            ),
            initial_failed_ordinary=dict(
                tests=998,
                passed=994,
                failed=4,
                failed_cases=initial_failed,
                junit_checksum=digest(ROOT / ".pytest_cache/m21-ordinary-initial.xml"),
                reason="fixed local ValidationError import shadowing existing CLI handlers",
            ),
            database_observations=records,
            installed=installed,
            frontend=node_receipt(ROOT / ".pytest_cache/m21-frontend.log", 70),
            api_examples=node_receipt(ROOT / ".pytest_cache/m21-api-example.log", 5),
            local_build_log_checksum=digest(build),
            source_files=len(sources),
            generated_typescript_types=184,
            generated_typescript_checksum=digest(web_contracts),
            dependency_lock_checksum=digest(ROOT / "uv.lock"),
            static_check_logs={
                name: digest(ROOT / f".pytest_cache/m21-{name}.log")
                for name in ("ruff", "format", "mypy-windows", "mypy-linux")
            },
            source_tree_hash="sha256:" + tree.hexdigest(),
            source_hash_algorithm="sorted package-relative POSIX path + NUL + bytes + NUL",
            mesh_implementation_hash=mesh_pin(),
            **pins,
            verification_sources={
                name: digest(ROOT / name)
                for name in (
                    "tests/numerical/meshing/test_explicit.py",
                    "tests/integration/db/test_meshing.py",
                )
            },
            openapi_checksum=digest(ROOT / "contracts/openapi.json"),
            http_paths=len(
                json.loads((ROOT / "contracts/openapi.json").read_text("utf-8"))["paths"]
            ),
            domain_schemas=len(list((ROOT / "contracts").glob("*.schema.json"))),
            cli_samples=samples(args.runtime_python.resolve()),
            pending_M21=[
                "simple-region automatic generation",
                "generated nodes/interpolation and source mapping",
                "frozen plan mesh-artifact selection",
            ],
            M24="DEFERRED user-owned 3D integration; PyniteFEA 3.2.0 unchanged",
            gate_G1=False,
            gate_G2=False,
        ),
    )


if __name__ == "__main__":
    main()
