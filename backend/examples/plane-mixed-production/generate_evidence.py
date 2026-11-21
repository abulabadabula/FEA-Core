"""Actual installed mixed CLI bundles and scoped real Worker publication receipts."""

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

from fea_backend.domain.contracts import PlanInput, ResultBundle
from fea_backend.domain.models import CanonicalModel
from fea_backend.postprocessing.plane import checker_hash
from fea_backend.postprocessing.version import implementation_hash as post_hash
from fea_backend.solvers.native.plane import implementation_hash as solver_hash
from fea_backend.solvers.native.plane_adapter import NativePlaneAdapter
from fea_backend.solvers.native.plane_mixed_verification import benchmark_mixed
from fea_backend.solvers.native.plane_verification import verification_report

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
HELPERS = runpy.run_path(str(ROOT / "examples/plane-freezing/generate_evidence.py"))
digest, junit, node_receipt = (HELPERS[k] for k in ("digest", "junit", "node_receipt"))
PREFIX = "m20-mixed-production"


def save(name, data):
    (HERE / name).write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime-python", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--baseline-run-dir", type=Path, required=True)
    parser.add_argument("--pytest-dir", type=Path, required=True)
    args = parser.parse_args()
    run = args.run_dir.resolve()
    assert run.parent == (ROOT / ".pg-test").resolve()
    receipt = json.loads((run / "result.json").read_text("utf-8"))
    assert receipt["exit_code"] == 0 and not receipt["timed_out"] and receipt["stopped_after_tests"]
    assert receipt["database_data_cleanup"] == "removed_after_success"
    assert not receipt["database_data_retained"] and not (run / "data").exists()
    ordinary = junit(ROOT / f".pytest_cache/{PREFIX}-ordinary.xml")
    database = junit(run / "pytest.xml")
    selection = re.search(
        r"collected (\d+) items / (\d+) deselected / (\d+) selected",
        (run / "pytest.log").read_text("utf-8"),
    )
    assert selection and tuple(map(int, selection.groups())) == (266, 258, 8)
    assert ordinary["tests"] == 916 and database["tests"] == 8
    assert (
        len(
            [
                c
                for c in ordinary["cases"]
                if c["class_name"].endswith("plane2d.test_mixed_production")
            ]
        )
        == 26
    )
    assert (
        len(
            [
                c
                for c in ordinary["cases"]
                if c["name"].startswith(
                    "test_real_isolated_mixed_policy_members_points_and_rotations"
                )
            ]
        )
        == 6
    )
    assert (
        len(
            [
                c
                for c in database["cases"]
                if c["class_name"].endswith("test_plane_mixed_production")
            ]
        )
        == 8
    )
    baseline = args.baseline_run_dir.resolve()
    assert baseline.parent == (ROOT / ".pg-test").resolve()
    baseline_receipt = json.loads((baseline / "result.json").read_text("utf-8"))
    assert baseline_receipt["stopped_after_tests"] and baseline_receipt["database_data_retained"]
    assert baseline_receipt["exit_code"] == 1 and not baseline_receipt["timed_out"]
    baseline_selection = re.search(
        r"collected (\d+) items / (\d+) deselected / (\d+) selected",
        (baseline / "pytest.log").read_text("utf-8"),
    )
    assert baseline_selection and tuple(map(int, baseline_selection.groups())) == (266, 229, 37)
    baseline_cases = list(ElementTree.parse(baseline / "pytest.xml").iter("testcase"))
    assert len(baseline_cases) == 37
    assert not any(
        c.find("error") is not None or c.find("skipped") is not None for c in baseline_cases
    )
    failed = [c for c in baseline_cases if c.find("failure") is not None]
    assert len(failed) == 1 and failed[0].attrib["name"].endswith("[double-release]")
    assert "StopIteration" in failed[0].find("failure").attrib["message"]
    initial_ids = {(c.attrib["classname"], c.attrib["name"]) for c in baseline_cases}
    initial_passed = {
        (c.attrib["classname"], c.attrib["name"])
        for c in baseline_cases
        if c.find("failure") is None
    }
    final_ids = {(c["class_name"], c["name"]) for c in database["cases"]}
    assert final_ids <= initial_ids and initial_ids == initial_passed | final_ids
    effective_database = dict(
        tests=len(initial_ids),
        failures=0,
        errors=0,
        skipped=0,
        basis=(
            "37 distinct cases: 36 initial passes plus 8 successful mixed production retests "
            "after a test-only station lookup correction"
        ),
        baseline_run=baseline.relative_to(ROOT).as_posix(),
        baseline_receipt_checksum=digest(baseline / "result.json"),
        baseline_junit_checksum=digest(baseline / "pytest.xml"),
        initial=dict(
            tests=37,
            passed=36,
            failures=1,
            errors=0,
            skipped=0,
            failed_test=failed[0].attrib["name"],
            data_retained=True,
        ),
        followup=database,
    )
    records = [
        json.loads(p.read_text("utf-8")) for p in args.pytest_dir.rglob("mixed-production-*.json")
    ]
    assert len(records) == 6 and len({r["case"] for r in records}) == 6
    assert all(
        r["quality"] == "passed"
        and r["child_exit_code"] == 0
        and r["member_rows"] >= 5
        and r["point_rows"] in {2, 4}
        and r["unauthorized_rejected"]
        and r["foreign_tenant_rejected"]
        and r["immutable_revision_unchanged"]
        for r in records
    )
    sources = sorted((ROOT / "src/fea_backend").rglob("*.py"))
    assert len(sources) == 167
    installed = {
        kind: json.loads(
            (ROOT / f".pytest_cache/{PREFIX}-installed-{kind}.json").read_text("utf-8-sig")
        )
        for kind in ("base", "full")
    }
    assert all(
        r["installed_sources_equal"] == len(sources)
        and r["isolated_native_child"]
        and r["packaged_migrations_without_checkout"]
        for r in installed.values()
    )
    build = ROOT / f".pytest_cache/{PREFIX}-build.log"
    assert re.search(r"\bbuilt in [\d.]+s\b", build.read_text("utf-8-sig"))
    for target in ("windows", "linux"):
        assert "Success: no issues found in 167 source files" in (
            ROOT / f".pytest_cache/{PREFIX}-mypy-{target}.log"
        ).read_text("utf-8-sig")
    cases = [
        ("cst-frame-stress", "cst", "plane-stress", "frame2d", ""),
        ("q4-frame-strain", "q4", "plane-strain", "frame2d", ""),
        ("cst-truss-strain", "cst", "plane-strain", "truss2d", ""),
        ("q4-truss-stress", "q4", "plane-stress", "truss2d", ""),
        ("single-release", "q4", "plane-stress", "frame2d", "one"),
        ("double-release", "q4", "plane-stress", "frame2d", "both"),
    ]
    samples = []
    for name, topology, mode, kind, release in cases:
        model = CanonicalModel.model_validate(benchmark_mixed(topology, mode, kind, release))
        request = PlanInput.model_validate(
            dict(
                analysis=dict(
                    kind="linear_static",
                    case_ids=["case:1"],
                    output_fields=[
                        "nodal_translation",
                        "nodal_rotation",
                        "support_force",
                        "support_moment",
                        "member_force",
                        "member_displacement",
                        "plane_stress",
                        "plane_strain",
                    ],
                    wall_time_seconds=60,
                    memory_mib=256,
                ),
                solver=dict(allowed_engines=["native-plane-2d"]),
                settings=dict(
                    solver_options=[dict(name="member_stations", value=5)], postprocessing={}
                ),
            )
        )
        save(name + ".model.json", model.model_dump(mode="json"))
        save(name + ".request.json", request.model_dump(mode="json"))
        completed = subprocess.run(
            [
                str(args.runtime_python.resolve()),
                "-I",
                "-m",
                "fea_backend.cli",
                "solve-model",
                str(HERE / (name + ".model.json")),
                "--request",
                str(HERE / (name + ".request.json")),
                "--engine",
                "native-plane-2d",
                "--normalize",
                "--revision-id",
                str(UUID(int=20)),
                "--attempt-id",
                str(UUID(int=121)),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert completed.returncode == 0, completed.stdout + completed.stderr
        bundle = ResultBundle.model_validate_json(completed.stdout)
        assert bundle.quality == "passed"
        assert (
            bundle.normalization.summary.extrema_basis
            == "member_polynomial_candidates_and_raw_integration_points"
        )
        midpoint_checked = False
        for row in bundle.fields:
            if row.field == "plane_stress":
                assert math.isclose(
                    row.components[0], 0 if release else 1200, rel_tol=3e-11, abs_tol=1e-7
                )
            if row.field == "member_force" and not release:
                assert math.isclose(
                    row.components[0],
                    10.92 if mode == "plane-strain" else 12,
                    rel_tol=3e-11,
                    abs_tol=1e-7,
                )
            if (
                row.field == "member_displacement"
                and row.station is not None
                and math.isclose(row.station, 0.5, rel_tol=0, abs_tol=1e-12)
                and release
            ):
                expected = -1000 / (200e9 * 1e-5) * (5 / 384 if release == "both" else 1 / 192)
                assert math.isclose(row.components[1], expected, rel_tol=3e-11, abs_tol=1e-12)
                midpoint_checked = True
        assert not release or midpoint_checked
        save(name + ".bundle.json", bundle.model_dump(mode="json"))
        samples.append(
            dict(
                name=name,
                source_checksum=digest(HERE / (name + ".model.json")),
                request_checksum=digest(HERE / (name + ".request.json")),
                bundle_checksum=digest(HERE / (name + ".bundle.json")),
                quality=bundle.quality,
                field_rows=len(bundle.fields),
                database_published=False,
                execution="actual installed CLI frozen plan/shared normalizer",
            )
        )
    save("verification.json", verification_report(NativePlaneAdapter()))
    tree = hashlib.sha256()
    for path in sources:
        tree.update(
            path.relative_to(ROOT / "src/fea_backend").as_posix().encode()
            + b"\0"
            + path.read_bytes()
            + b"\0"
        )
    save(
        "acceptance.json",
        dict(
            substage="M20 mixed production normalization and Worker publication",
            module_status="PARTIAL",
            substage_status="READY_FOR_REVIEW",
            ordinary=ordinary,
            postgres=dict(
                **effective_database,
                followup_collected=266,
                followup_deselected=258,
                followup_selected=8,
                browser_cases_not_collected=2,
                full_database_suite=False,
                browser_run=False,
                scope=(
                    "mixed/pure-plane production, mixed frozen authorization; "
                    "all existing Worker and shared postprocessing policy cases"
                ),
            ),
            postgres_run=run.relative_to(ROOT).as_posix(),
            postgres_receipt_checksum=digest(run / "result.json"),
            successful_database_data_removed=True,
            database_observations=records,
            installed=installed,
            frontend=node_receipt(ROOT / f".pytest_cache/{PREFIX}-frontend.log", 70),
            api_examples=node_receipt(ROOT / f".pytest_cache/{PREFIX}-api-example.log", 5),
            local_build_log_checksum=digest(build),
            source_files=len(sources),
            source_tree_hash="sha256:" + tree.hexdigest(),
            source_hash_algorithm="sorted package-relative POSIX path + NUL + bytes + NUL",
            solver_implementation_hash=solver_hash(),
            checker_implementation_hash=checker_hash(),
            shared_postprocessor_hash=post_hash(),
            verification_sources={
                name: digest(ROOT / name)
                for name in (
                    "tests/numerical/plane2d/test_mixed_production.py",
                    "tests/reliability/workers/test_numerical.py",
                    "tests/integration/db/test_plane_mixed_production.py",
                    "tests/integration/db/test_plane_mixed.py",
                    "tests/numerical/plane2d/test_production.py",
                )
            },
            pynite_engine_hash=digest(ROOT / "src/fea_backend/solvers/pynite_adapter/engine.py"),
            openapi_checksum=digest(ROOT / "contracts/openapi.json"),
            http_paths=len(
                json.loads((ROOT / "contracts/openapi.json").read_text("utf-8"))["paths"]
            ),
            domain_schemas=len(list((ROOT / "contracts").glob("*.schema.json"))),
            cli_samples=samples,
            verification_checksum=digest(HERE / "verification.json"),
            mixed_production_enabled_when_explicit_plane_engine_allowed=True,
            pending=[
                "extra plane/mixed postprocessing combinations and envelopes",
                "M22 moment-transferring frame/plane joints",
                "Linux actual isolation and target cloud acceptance",
                "M24 user-owned 3D integration deferred",
            ],
            gate_G1=False,
            gate_G2=False,
        ),
    )


if __name__ == "__main__":
    main()
