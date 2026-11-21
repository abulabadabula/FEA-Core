"""Installed rectangle meshing/solving/checking plus actual scoped test receipts."""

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
from fea_backend.domain.plane import PlaneSolveRequest, PlaneSolveResult
from fea_backend.postprocessing.plane import checker_hash
from fea_backend.postprocessing.version import implementation_hash as post_hash
from fea_backend.preprocessing.meshing import implementation_hash as mesh_pin
from fea_backend.solvers.native.plane import implementation_hash as solver_hash
from fea_backend.solvers.native.plane_verification import benchmark_model

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
HELPERS = runpy.run_path(str(ROOT / "examples/plane-freezing/generate_evidence.py"))
digest, junit, node_receipt = (HELPERS[k] for k in ("digest", "junit", "node_receipt"))
PREFIX = "m21-generation"


def save(name, value):
    (HERE / name).write_text(
        json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def samples(runtime):
    cases = [(t, m, "base") for t in ("plane3", "plane4") for m in ("plane-stress", "plane-strain")]
    cases += [(t, "plane-stress", "refined") for t in ("plane3", "plane4")]
    observed = []
    for topology, mode, refinement in cases:
        name = f"{topology}-{mode}-{refinement}"
        source = benchmark_model("q4", mode)
        source["loads"].append(dict(source["loads"][0], id="left", edge=3, value=[-1200, 0, 0]))
        target = 0.25 if refinement == "refined" else 0.5
        request = MeshRequest.model_validate(
            dict(
                model=source,
                revision_id=str(UUID(int=213)),
                settings=dict(
                    generator="generate",
                    generator_version="structured-rectangle/1",
                    target_size_m=target,
                    generation=dict(output_topology=topology),
                ),
            )
        )
        mesh_path = HERE / f"{name}.mesh-request.json"
        save(mesh_path.name, request.model_dump(mode="json"))
        result = MeshBuildResult.model_validate_json(
            subprocess.check_output(
                [str(runtime), "-I", "-m", "fea_backend.cli", "mesh-check", str(mesh_path)],
                cwd=ROOT,
            )
        )
        mesh = result.mesh
        assert mesh and mesh.generation and result.quality.passed
        assert mesh.generation.generated_model.supports == mesh.generation.source_model.supports
        assert not mesh.quality.analysis_ready and not mesh.quality.stability_checked
        assert max(c.maximum_edge_m for c in mesh.quality.cells) <= target * (1 + 1e-12)
        save(f"{name}.mesh-result.json", result.model_dump(mode="json"))
        numeric_request = PlaneSolveRequest(
            model=mesh.generation.generated_model,
            revision_id=mesh.revision_id,
            compiler=mesh.compiler_settings,
        )
        solve_path = HERE / f"{name}.solve-request.json"
        save(solve_path.name, numeric_request.model_dump(mode="json"))
        numeric = PlaneSolveResult.model_validate_json(
            subprocess.check_output(
                [str(runtime), "-I", "-m", "fea_backend.cli", "plane-solve", str(solve_path)],
                cwd=ROOT,
            )
        )
        assert numeric.compiled_hash == mesh.compiled_hash
        assert numeric.revision_hash == mesh.generation.generated_model_hash != mesh.revision_hash
        assert all(
            math.isclose(p.stress[0], 1200, abs_tol=2e-7)
            and math.isclose(p.sigma_zz, 360 if mode == "plane-strain" else 0, abs_tol=2e-7)
            for e in numeric.plane_elements
            for p in e.points
        )
        raw_path = HERE / f"{name}.solve-result.json"
        save(raw_path.name, numeric.model_dump(mode="json"))
        quality = json.loads(
            subprocess.check_output(
                [
                    str(runtime),
                    "-I",
                    "-m",
                    "fea_backend.cli",
                    "plane-check",
                    str(solve_path),
                    "--result",
                    str(raw_path),
                ],
                cwd=ROOT,
            )
        )
        assert quality["quality"]["status"] == "passed"
        save(f"{name}.quality.json", quality)
        observed.append(
            dict(
                name=name,
                mesh_hash=mesh.mesh_hash,
                cache_key=mesh.cache_key,
                source_revision_hash=mesh.revision_hash,
                generated_model_hash=mesh.generation.generated_model_hash,
                compiled_hash=mesh.compiled_hash,
                nodes=len(mesh.nodes),
                elements=len(mesh.elements),
                render_facets=len(mesh.render_facets),
                source_supports_preserved=True,
                quality="passed",
                checksums={
                    suffix: digest(HERE / f"{name}.{suffix}.json")
                    for suffix in (
                        "mesh-request",
                        "mesh-result",
                        "solve-request",
                        "solve-result",
                        "quality",
                    )
                },
                execution="actual isolated installed mesh-check, plane-solve and plane-check CLI",
                database_published=False,
                mesh_consumed_by_plan=False,
            )
        )
    return observed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime-python", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--early-run-dir", type=Path, required=True)
    parser.add_argument("--pytest-dir", type=Path, required=True)
    args = parser.parse_args()
    run, early = args.run_dir.resolve(), args.early_run_dir.resolve()
    for directory in (run, early):
        assert directory.parent == (ROOT / ".pg-test").resolve()
        receipt = json.loads((directory / "result.json").read_text("utf-8"))
        assert (
            receipt["exit_code"] == 0
            and not receipt["timed_out"]
            and receipt["stopped_after_tests"]
        )
        assert receipt["database_data_cleanup"] == "removed_after_success"
        assert not receipt["database_data_retained"] and not (directory / "data").exists()
    ordinary = junit(ROOT / f".pytest_cache/{PREFIX}-ordinary.xml")
    focused = junit(ROOT / f".pytest_cache/{PREFIX}-focused.xml")
    database = junit(run / "pytest.xml")
    initial_db = junit(early / "pytest.xml")
    assert (ordinary["tests"], focused["tests"], database["tests"], initial_db["tests"]) == (
        1041,
        86,
        54,
        6,
    )
    assert (
        len([c for c in ordinary["cases"] if c["class_name"].endswith("meshing.test_generation")])
        == 43
    )
    assert (
        len([c for c in database["cases"] if c["class_name"].endswith("test_mesh_generation")]) == 6
    )
    selection = re.search(
        r"collected (\d+) items / (\d+) deselected / (\d+) selected",
        (run / "pytest.log").read_text("utf-8"),
    )
    assert selection and tuple(map(int, selection.groups())) == (284, 230, 54)
    records = [
        json.loads(p.read_text("utf-8")) for p in args.pytest_dir.rglob("generated-mesh-*.json")
    ]
    assert len(records) == 4 and len({(r["topology"], r["mode"]) for r in records}) == 4
    assert all(
        r["quality"] == "passed"
        and r["child_exit_code"] == 0
        and r["sdk_asgi"]
        and r["validation_read_only"]
        and r["source_revision_unchanged"]
        and r["foreign_tenant_rejected"]
        and r["source_mapping_checked"]
        and r["separate_derived_revision"]
        and not r["mesh_consumed_by_plan"]
        and r["source_compiled_hash"] != r["derived_compiled_hash"]
        for r in records
    )
    installed = {
        name: json.loads(
            (ROOT / f".pytest_cache/{PREFIX}-installed-{name}.json").read_text("utf-8-sig")
        )
        for name in ("base", "full")
    }
    sources = sorted((ROOT / "src/fea_backend").rglob("*.py"))
    assert len(sources) == 174 and all(
        v["installed_sources_equal"] == 174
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
    old = json.loads((ROOT / "examples/explicit-mesh/acceptance.json").read_text("utf-8"))
    pins = dict(
        solver_implementation_hash=solver_hash(),
        checker_implementation_hash=checker_hash(),
        shared_postprocessor_hash=post_hash(),
        pynite_engine_hash=digest(ROOT / "src/fea_backend/solvers/pynite_adapter/engine.py"),
    )
    assert all(old[k] == v for k, v in pins.items())
    for target in ("windows", "linux"):
        assert "Success: no issues found in 174 source files" in (
            ROOT / f".pytest_cache/{PREFIX}-mypy-{target}.log"
        ).read_text("utf-8-sig")
    assert "All checks passed!" in (ROOT / f".pytest_cache/{PREFIX}-ruff.log").read_text(
        "utf-8-sig"
    )
    assert "already formatted" in (ROOT / f".pytest_cache/{PREFIX}-format.log").read_text(
        "utf-8-sig"
    )
    build = ROOT / f".pytest_cache/{PREFIX}-build.log"
    assert "built in" in build.read_text("utf-8-sig")
    initial_cases = list(
        ElementTree.parse(ROOT / f".pytest_cache/{PREFIX}-focused-initial.xml").iter("testcase")
    )
    assert (
        len(initial_cases) == 81 and sum(c.find("failure") is not None for c in initial_cases) == 13
    )
    crash_run = ROOT / ".pg-test/run-f351311f3e194b5bafc82685f70bf49c"
    crash = json.loads((crash_run / "result.json").read_text("utf-8"))
    assert crash["exit_code"] == 3221225477 and not crash["timed_out"]
    assert crash["stopped_after_tests"] and crash["database_data_retained"]
    failed_retry = ROOT / ".pg-test/run-4abe4b1f07fd457caf866aa1bc36f9db"
    retry_receipt = json.loads((failed_retry / "result.json").read_text("utf-8"))
    assert retry_receipt["exit_code"] == 1 and retry_receipt["stopped_after_tests"]
    assert retry_receipt["test_totals"] == dict(tests=6, failures=2, errors=0, skipped=0)
    assert retry_receipt["database_data_retained"]
    web = ROOT.parent / "frontend/src/lib/backend/contracts.ts"
    assert len(re.findall(r"^export type ", web.read_text("utf-8"), re.M)) == 188
    save(
        "acceptance.json",
        dict(
            substage="M21 conforming structured rectangle generation and provenance",
            module_status="PARTIAL",
            substage_status="READY_FOR_REVIEW",
            ordinary=ordinary,
            focused=focused,
            postgres=dict(
                **database,
                collected=284,
                selected=54,
                deselected=230,
                browser_cases_not_collected=2,
                full_database_suite=False,
                browser_run=False,
                scope=(
                    "generation, explicit meshes, artifacts, preprocessing, pure plane "
                    "production and all existing Worker cases"
                ),
            ),
            postgres_run=run.relative_to(ROOT).as_posix(),
            postgres_receipt_checksum=digest(run / "result.json"),
            successful_database_data_removed=True,
            early_postgres=dict(
                **initial_db,
                run=early.relative_to(ROOT).as_posix(),
                receipt_checksum=digest(early / "result.json"),
            ),
            database_observations=records,
            initial_native_crash=dict(
                run=crash_run.relative_to(ROOT).as_posix(),
                receipt_checksum=digest(crash_run / "result.json"),
                log_checksum=digest(crash_run / "pytest.log"),
                exit_code=crash["exit_code"],
                stopped=True,
                database_data_retained=True,
                junit_incomplete=True,
                cause="Windows native access violation; root cause unconfirmed",
            ),
            failed_retry=dict(
                run=failed_retry.relative_to(ROOT).as_posix(),
                receipt_checksum=digest(failed_retry / "result.json"),
                tests=6,
                passed=4,
                failed=2,
                native_crash_reproduced=False,
                database_data_retained=True,
                cause="test used a nested error code; corrected to existing top-level code",
            ),
            installed=installed,
            initial_focused=dict(
                tests=81,
                passed=68,
                failed=13,
                junit_checksum=digest(ROOT / f".pytest_cache/{PREFIX}-focused-initial.xml"),
                reason=(
                    "test compared raw collection order rather than canonical hash and "
                    "misspelled existing holes error code; no solver/quality threshold change"
                ),
            ),
            frontend=node_receipt(ROOT / f".pytest_cache/{PREFIX}-frontend.log", 70),
            api_examples=node_receipt(ROOT / f".pytest_cache/{PREFIX}-api-example.log", 5),
            local_build_log_checksum=digest(build),
            source_files=174,
            source_tree_hash="sha256:" + tree.hexdigest(),
            source_hash_algorithm="sorted package-relative POSIX path + NUL + bytes + NUL",
            mesh_implementation_hash=mesh_pin(),
            **pins,
            generated_typescript_types=188,
            generated_typescript_checksum=digest(web),
            dependency_lock_checksum=digest(ROOT / "uv.lock"),
            static_check_logs={
                name: digest(ROOT / f".pytest_cache/{PREFIX}-{name}.log")
                for name in ("ruff", "format", "mypy-windows", "mypy-linux")
            },
            verification_sources={
                name: digest(ROOT / name)
                for name in (
                    "tests/numerical/meshing/test_generation.py",
                    "tests/integration/db/test_mesh_generation.py",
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
                "frozen plan mesh-artifact selection",
                "compatible subdivision of boundary members at load/section discontinuities",
            ],
            unsupported_generation=[
                "triangular/skew source regions",
                "holes/arbitrary CAD",
                "constraints/groups/mass/functions",
            ],
            M24="DEFERRED; PyniteFEA 3.2.0 unchanged",
            gate_G1=False,
            gate_G2=False,
        ),
    )


if __name__ == "__main__":
    main()
