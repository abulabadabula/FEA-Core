"""Executed canonical edge-load / immutable revision evidence; preserve prior receipts."""

import argparse
import hashlib
import json
import math
import platform
import re
import subprocess
from pathlib import Path
from xml.etree import ElementTree

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.plane import PlaneSolveRequest, PlaneSolveResult
from fea_backend.postprocessing.version import implementation_hash as post_hash
from fea_backend.solvers.native.plane import implementation_hash

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent


def digest(path):
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def junit(path):
    report = ElementTree.parse(path)
    cases = list(report.iter("testcase"))
    assert cases and not any(
        case.find(kind) is not None for case in cases for kind in ("failure", "error", "skipped")
    )
    return dict(
        tests=len(cases),
        failures=0,
        errors=0,
        skipped=0,
        seconds=sum(float(s.attrib["time"]) for s in report.iter("testsuite")),
        sha256=digest(path),
        cases=[dict(name=c.attrib["name"], class_name=c.attrib["classname"]) for c in cases],
    )


def node_receipt(path, expected):
    value = path.read_text("utf-8-sig")
    assert re.search(rf"\btests {expected}\b", value)
    assert re.search(rf"\bpass {expected}\b", value)
    assert all(re.search(rf"\b{key} 0\b", value) for key in ("fail", "cancelled", "skipped"))
    return dict(tests=expected, failures=0, skipped=0, sha256=digest(path))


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
    ordinary = junit(ROOT / ".pytest_cache/m20-freezing-ordinary.xml")
    database = junit(run / "pytest.xml")
    assert ordinary["tests"] == 757 and database["tests"] == 245
    new_numerical = [
        c["name"]
        for c in ordinary["cases"]
        if c["class_name"].endswith("plane2d.test_frozen_loads")
    ]
    retention = [
        c["name"] for c in ordinary["cases"] if c["class_name"].endswith("test_postgres_retention")
    ]
    new_db = [c["name"] for c in database["cases"] if c["class_name"].endswith("test_plane_loads")]
    assert len(new_numerical) == 31 and len(retention) == 14 and len(new_db) == 7
    records = [
        json.loads(p.read_text("utf-8")) for p in args.pytest_dir.rglob("frozen-edge-*.json")
    ]
    assert len(records) == 4
    assert {(r["topology"], r["mode"]) for r in records} == {
        (t, m) for t in ("cst", "q4") for m in ("plane-stress", "plane-strain")
    }
    assert all(
        r["old_revision_unchanged"]
        and not r["production_plane_plan"]
        and r["old_force_x_N"] == 120.0
        and r["new_force_x_N"] == 240.0
        for r in records
    )
    source = ROOT / "src/fea_backend"
    sources = sorted(source.rglob("*.py"))
    installed = {
        name: json.loads(
            (ROOT / f".pytest_cache/m20-freezing-installed-{name}.json").read_text("utf-8-sig")
        )
        for name in ("base", "full")
    }
    assert all(
        v["installed_sources_equal"] == len(sources)
        and v["isolated_native_child"]
        and v["packaged_migrations_without_checkout"]
        for v in installed.values()
    )
    observed = []
    for topology in ("cst", "q4"):
        for mode in ("plane-stress", "plane-strain"):
            name = f"{topology}-{mode}"
            value = json.loads((ROOT / f"examples/plane/{name}.request.json").read_text("utf-8"))
            value["model"]["loads"].extend(
                dict(
                    id=v["id"],
                    kind="edge_traction",
                    pattern_id=v["pattern_id"],
                    target_id=v["element_id"],
                    edge=v["edge"],
                    coordinate_system="global",
                    value=[*v["traction"], 0.0],
                )
                for v in value["edge_tractions"]
            )
            value["edge_tractions"] = []
            request = PlaneSolveRequest.model_validate(value)
            request_path = HERE / f"{name}.request.json"
            canonical_path = HERE / f"{name}.canonical.json"
            request_path.write_text(request.model_dump_json(indent=2) + "\n", encoding="utf-8")
            canonical_path.write_text(
                request.model.model_dump_json(indent=2) + "\n", encoding="utf-8"
            )
            result = PlaneSolveResult.model_validate_json(
                subprocess.check_output(
                    [
                        str(args.runtime_python.resolve()),
                        "-m",
                        "fea_backend.cli",
                        "plane-solve",
                        str(request_path),
                    ],
                    text=True,
                    timeout=60,
                )
            )
            compiled = json.loads(
                subprocess.check_output(
                    [
                        str(args.runtime_python.resolve()),
                        "-m",
                        "fea_backend.cli",
                        "compile-model",
                        str(canonical_path),
                        "--revision-id",
                        str(request.revision_id),
                    ],
                    text=True,
                    timeout=60,
                )
            )
            model = AnalysisModel.model_validate(compiled["model"])
            assert model.compiled_hash == result.compiled_hash
            assert model.revision_hash == result.revision_hash
            assert all(load.kind == "edge_traction" and load.edge == 1 for load in model.loads)
            assert result.implementation_hash == implementation_hash()
            force = sum(
                result.cases[0].applied_loads[d.index]
                for d in result.dof_map.entries
                if d.dof == "UX"
            )
            assert math.isclose(force, 120.0, rel_tol=1e-13)
            expected_u = (0.91 if mode == "plane-strain" else 1.0) * 1200.0 / 200e9
            ux = next(
                result.cases[0].displacements[d.index]
                for d in result.dof_map.entries
                if d.node_id == "node:c" and d.dof == "UX"
            )
            assert math.isclose(ux, expected_u, rel_tol=3e-11)
            for element in result.plane_elements:
                for ip in element.points:
                    assert math.isclose(ip.stress[0], 1200.0, rel_tol=3e-11)
                    assert math.isclose(
                        ip.sigma_zz, 360.0 if mode == "plane-strain" else 0.0, abs_tol=1e-9
                    )
            result_path = HERE / f"{name}.result.json"
            result_path.write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")
            observed.append(
                dict(
                    name=name,
                    force_x_N=force,
                    corner_ux_m=ux,
                    expected_corner_ux_m=expected_u,
                    revision_hash=result.revision_hash,
                    compiled_hash=result.compiled_hash,
                    result_sha256=digest(result_path),
                )
            )
    historical = json.loads((ROOT / "examples/plane/acceptance.json").read_text("utf-8"))
    kernel = digest(source / "solvers/pynite_adapter/engine.py")
    assert kernel == historical["pynite_kernel_hash"]
    assert post_hash() == historical["postprocessor_implementation_hash"]
    tree = hashlib.sha256()
    for path in sources:
        tree.update(
            path.relative_to(source).as_posix().encode() + b"\0" + path.read_bytes() + b"\0"
        )
    value = dict(
        module="M20",
        status="PARTIAL",
        substage="canonical_edge_traction_freezing",
        substage_ready_for_review=True,
        platform=platform.platform(),
        python=platform.python_version(),
        source_files=len(sources),
        source_tree_hash="sha256:" + tree.hexdigest(),
        plane_implementation_hash=implementation_hash(),
        ordinary=ordinary,
        database=database,
        frozen_load_tests=new_numerical,
        retention_tests=retention,
        frozen_load_database_tests=new_db,
        immutable_revision_observations=sorted(records, key=lambda r: (r["topology"], r["mode"])),
        installed=installed,
        installation_directory_reused=".venv-m20-installed",
        observed=observed,
        postgres_receipt=(run / "result.json").relative_to(ROOT).as_posix(),
        postgres_stopped=True,
        new_successful_database_data_removed=True,
        failed_run_retention_receipt=".pg-test/run-8a2e738e6fba4f23bd00447a6f4cd5ef/result.json",
        historical_cluster_bulk_cleanup=False,
        production_plane_capability=False,
        frontend=node_receipt(ROOT / ".pytest_cache/m20-freezing-frontend.log", 70),
        api_example=node_receipt(ROOT / ".pytest_cache/m20-freezing-api-example.log", 5),
        test_harness_hash=digest(ROOT / "scripts/run_postgres_tests.py"),
        dependency_lock_hash=digest(ROOT / "uv.lock"),
        openapi_hash=digest(ROOT / "contracts/openapi.json"),
        domain_schemas=len(list((ROOT / "contracts").glob("*.schema.json"))),
        http_paths=len(json.loads((ROOT / "contracts/openapi.json").read_text("utf-8"))["paths"]),
        pynite_kernel_hash=kernel,
        postprocessor_implementation_hash=post_hash(),
        historical_receipt_hashes={
            str(p.relative_to(ROOT)): digest(p)
            for p in (
                ROOT / "examples/runtime/acceptance.json",
                ROOT / "examples/release/acceptance.json",
                ROOT / "examples/recovery/acceptance.json",
                ROOT / "examples/proposals/acceptance.json",
                ROOT / "examples/plane/acceptance.json",
            )
        },
        G1_accepted=False,
        G2_accepted=False,
        next=(
            "portable plane raw, shared quality/provenance, production plan and Worker publication"
        ),
    )
    (HERE / "acceptance.json").write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            dict(
                ordinary=ordinary["tests"],
                database=database["tests"],
                examples=len(observed),
                successful_database_data_removed=True,
            )
        )
    )


if __name__ == "__main__":
    main()
