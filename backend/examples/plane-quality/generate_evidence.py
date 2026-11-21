"""Executed portable-plane checks, including a rejected coherent forgery; no old rewrites."""

import argparse
import hashlib
import json
import math
import platform
import runpy
import subprocess
from pathlib import Path

from fea_backend.domain.plane import PlaneCheckResult, PlaneSolveRequest, PlaneSolveResult
from fea_backend.postprocessing.plane import checker_hash
from fea_backend.postprocessing.version import implementation_hash as shared_hash
from fea_backend.solvers.native.plane import implementation_hash as solver_hash

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
HELPERS = runpy.run_path(str(ROOT / "examples/plane-freezing/generate_evidence.py"))
digest, junit, node_receipt = (HELPERS[name] for name in ("digest", "junit", "node_receipt"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--pytest-dir", type=Path, required=True)
    parser.add_argument("--runtime-python", type=Path, required=True)
    args = parser.parse_args()
    run = args.run_dir.resolve()
    assert run.parent == (ROOT / ".pg-test").resolve()
    runtime = json.loads((run / "result.json").read_text("utf-8"))
    assert runtime["exit_code"] == 0 and not runtime["timed_out"] and runtime["stopped_after_tests"]
    assert runtime["database_data_cleanup"] == "removed_after_success"
    assert not runtime["database_data_retained"] and not (run / "data").exists()
    ordinary = junit(ROOT / ".pytest_cache/m20-quality-ordinary.xml")
    database = junit(run / "pytest.xml")
    assert ordinary["tests"] == 802 and database["tests"] == 27
    unit = [
        c["name"] for c in ordinary["cases"] if c["class_name"].endswith("plane2d.test_quality")
    ]
    db = [c["name"] for c in database["cases"] if c["class_name"].endswith("test_plane_quality")]
    assert len(unit) == 45 and len(db) == 4
    records = [
        json.loads(p.read_text("utf-8")) for p in args.pytest_dir.rglob("plane-quality-*.json")
    ]
    assert len(records) == 4 and all(
        r["quality"] == "passed"
        and r["tampered_quality"] == "failed"
        and r["revision_unchanged"]
        and r["foreign_revision_rejected"]
        and r["passed_checksum"] != r["tampered_checksum"]
        for r in records
    )
    source = ROOT / "src/fea_backend"
    sources = sorted(source.rglob("*.py"))
    installed = {
        name: json.loads(
            (ROOT / f".pytest_cache/m20-quality-installed-{name}.json").read_text("utf-8-sig")
        )
        for name in ("base", "full")
    }
    assert all(
        r["installed_sources_equal"] == len(sources)
        and r["isolated_native_child"]
        and r["packaged_migrations_without_checkout"]
        for r in installed.values()
    )
    runtime_python = str(args.runtime_python.resolve())

    def cli(*arguments):
        return subprocess.check_output(
            [runtime_python, "-m", "fea_backend.cli", *arguments], text=True, timeout=60
        )

    observed = []
    for topology in ("cst", "q4"):
        for kind in ("plane-stress", "plane-strain", "body-force"):
            name = f"{topology}-{kind}"
            source_folder = "plane" if kind == "body-force" else "plane-freezing"
            source_path = ROOT / "examples" / source_folder / f"{name}.request.json"
            request = PlaneSolveRequest.model_validate_json(source_path.read_text("utf-8"))
            request_path = HERE / f"{name}.request.json"
            result_path = HERE / f"{name}.result.json"
            request_path.write_text(request.model_dump_json(indent=2) + "\n", encoding="utf-8")
            raw = PlaneSolveResult.model_validate_json(cli("plane-solve", str(request_path)))
            assert raw.system is not None and raw.implementation_hash == solver_hash()
            result_path.write_text(raw.model_dump_json(indent=2) + "\n", encoding="utf-8")
            checked = PlaneCheckResult.model_validate_json(
                cli("plane-check", str(request_path), "--result", str(result_path))
            )
            assert checked.quality.status == "passed" and not checked.publication_ready
            assert checked.checker_implementation_hash == checker_hash()
            force = sum(
                raw.cases[0].applied_loads[d.index] for d in raw.dof_map.entries if d.dof == "UX"
            )
            assert math.isclose(force, 200.0 if kind == "body-force" else 120.0, rel_tol=1e-13)
            if kind != "body-force":
                expected = (0.91 if kind == "plane-strain" else 1.0) * 1200.0 / 200e9
                ux = next(
                    raw.cases[0].displacements[d.index]
                    for d in raw.dof_map.entries
                    if d.node_id == "node:c" and d.dof == "UX"
                )
                assert math.isclose(ux, expected, rel_tol=3e-11)
                for element in raw.plane_elements:
                    for point in element.points:
                        assert math.isclose(point.stress[0], 1200.0, rel_tol=3e-11)
                        assert math.isclose(
                            point.sigma_zz, 360.0 if kind == "plane-strain" else 0.0, abs_tol=1e-9
                        )
            else:
                ux, expected = None, None
            (HERE / f"{name}.check.json").write_text(
                checked.model_dump_json(indent=2) + "\n", encoding="utf-8"
            )
            observed.append(
                dict(
                    name=name,
                    force_x_N=force,
                    corner_ux_m=ux,
                    expected_corner_ux_m=expected,
                    csr_nonzeros=len(raw.system.stiffness.data),
                    quality=checked.quality.status,
                    checksum=checked.result_checksum,
                    result_sha256=digest(result_path),
                )
            )
    request_path = HERE / "q4-plane-stress.request.json"
    forged = json.loads((HERE / "q4-plane-stress.result.json").read_text("utf-8"))
    forged["system"]["stiffness"]["data"] = [2 * v for v in forged["system"]["stiffness"]["data"]]
    for case in forged["cases"]:
        for name in ("applied_loads", "reactions"):
            case[name] = [2 * v for v in case[name]]
        case["measurements"]["discrete_strain_energy"] *= 2
    for cell in forged["plane_elements"]:
        for point in cell["points"]:
            point["stress"] = [2 * v for v in point["stress"]]
    corrupt_path = HERE / "q4-coherent-forgery.result.json"
    corrupt_path.write_text(json.dumps(forged, indent=2) + "\n", encoding="utf-8")
    process = subprocess.run(
        [
            runtime_python,
            "-m",
            "fea_backend.cli",
            "plane-check",
            str(request_path),
            "--result",
            str(corrupt_path),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    rejected = PlaneCheckResult.model_validate_json(process.stdout)
    assert process.returncode == 2 and rejected.quality.status == "failed"
    failed = {metric.name for metric in rejected.quality.metrics if metric.status == "failed"}
    assert {
        "plane_stiffness",
        "plane_consistent_rhs",
        "plane_reactions",
        "plane_point_stress",
    } <= failed
    (HERE / "q4-coherent-forgery.check.json").write_text(
        rejected.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    previous = json.loads((ROOT / "examples/plane-freezing/acceptance.json").read_text("utf-8"))
    engine_hash = digest(source / "solvers/pynite_adapter/engine.py")
    assert engine_hash == previous["pynite_kernel_hash"]
    assert shared_hash() == previous["postprocessor_implementation_hash"]
    assert digest(ROOT / "contracts/openapi.json") == previous["openapi_hash"]
    tree = hashlib.sha256()
    for path in sources:
        tree.update(
            path.relative_to(source).as_posix().encode() + b"\0" + path.read_bytes() + b"\0"
        )
    value = dict(
        module="M20",
        status="PARTIAL",
        substage="portable_plane_independent_quality",
        substage_ready_for_review=True,
        platform=platform.platform(),
        python=platform.python_version(),
        source_files=len(sources),
        source_tree_hash="sha256:" + tree.hexdigest(),
        solver_implementation_hash=solver_hash(),
        checker_implementation_hash=checker_hash(),
        ordinary=ordinary,
        database=database,
        new_quality_tests=unit,
        new_database_tests=db,
        full_database_suite_run=False,
        browser_run=False,
        database_deselected=220,
        database_selection="plane_loads or plane_quality or workers",
        database_observations=sorted(records, key=lambda r: (r["topology"], r["mode"])),
        installed=installed,
        installed_environment_reused=".venv-m20-installed",
        observed=observed,
        coherent_forgery=dict(
            exit_code=process.returncode,
            status=rejected.quality.status,
            failed_metrics=sorted(failed),
            checksum=rejected.result_checksum,
        ),
        frontend=node_receipt(ROOT / ".pytest_cache/m20-quality-frontend.log", 70),
        api_example=node_receipt(ROOT / ".pytest_cache/m20-quality-api-example.log", 5),
        postgres_receipt=(run / "result.json").relative_to(ROOT).as_posix(),
        stopped_after_tests=True,
        database_data_removed=True,
        production_plane_capability=False,
        domain_schemas=len(list((ROOT / "contracts").glob("*.schema.json"))),
        http_paths=40,
        openapi_unchanged=True,
        openapi_hash=digest(ROOT / "contracts/openapi.json"),
        lock_hash=digest(ROOT / "uv.lock"),
        test_harness_hash=digest(ROOT / "scripts/run_postgres_tests.py"),
        pynite_kernel_hash=engine_hash,
        postprocessor_implementation_hash=shared_hash(),
        historical_receipt_hashes={
            str(p.relative_to(ROOT)): digest(p)
            for p in (
                ROOT / "examples/proposals/acceptance.json",
                ROOT / "examples/recovery/acceptance.json",
                ROOT / "examples/plane/acceptance.json",
                ROOT / "examples/plane-freezing/acceptance.json",
            )
        },
        G1_accepted=False,
        G2_accepted=False,
        next=(
            "shared mixed member/plane normalization, "
            "production plan/attempt and Worker publication"
        ),
    )
    (HERE / "acceptance.json").write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            dict(
                ordinary=ordinary["tests"],
                database_selected=database["tests"],
                examples=len(observed),
                coherent_forgery_rejected=True,
            )
        )
    )


if __name__ == "__main__":
    main()
