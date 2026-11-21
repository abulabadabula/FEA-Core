"""Actual installed CLI bundles plus complete ordinary and scoped PostgreSQL receipts."""

import argparse
import hashlib
import json
import math
import re
import runpy
import subprocess
from pathlib import Path
from uuid import UUID

from fea_backend.domain.contracts import PlanInput, ResultBundle
from fea_backend.domain.models import CanonicalModel
from fea_backend.postprocessing.plane import checker_hash
from fea_backend.postprocessing.version import implementation_hash as shared_hash
from fea_backend.solvers.native.plane import implementation_hash as solver_hash
from fea_backend.solvers.native.plane_adapter import NativePlaneAdapter
from fea_backend.solvers.native.plane_verification import benchmark_model, verification_report

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
HELPERS = runpy.run_path(str(ROOT / "examples/plane-freezing/generate_evidence.py"))
digest, junit, node_receipt = (HELPERS[k] for k in ("digest", "junit", "node_receipt"))


def save(name, data):
    (HERE / name).write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime-python", required=True, type=Path)
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--pytest-dir", required=True, type=Path)
    args = parser.parse_args()
    run = args.run_dir.resolve()
    assert run.parent == (ROOT / ".pg-test").resolve()
    runtime = json.loads((run / "result.json").read_text("utf-8"))
    assert runtime["exit_code"] == 0 and not runtime["timed_out"] and runtime["stopped_after_tests"]
    assert runtime["database_data_cleanup"] == "removed_after_success"
    assert not runtime["database_data_retained"] and not (run / "data").exists()
    ordinary = junit(ROOT / ".pytest_cache/m20-production-ordinary.xml")
    database = junit(run / "pytest.xml")
    selection = re.search(
        r"collected (\d+) items / (\d+) deselected / (\d+) selected",
        (run / "pytest.log").read_text("utf-8"),
    )
    assert selection and tuple(map(int, selection.groups())) == (254, 189, 65)
    assert database["tests"] == 65
    assert re.search(
        r"\bbuilt in [\d.]+s\b",
        (ROOT / ".pytest_cache/m20-production-build.log").read_text("utf-8-sig"),
    )
    new_unit = [c for c in ordinary["cases"] if c["class_name"].endswith("plane2d.test_production")]
    new_db = [c for c in database["cases"] if c["class_name"].endswith("test_plane_production")]
    assert ordinary["tests"] == 838 and len(new_unit) == 32 and len(new_db) == 7
    new_child = [
        c
        for c in ordinary["cases"]
        if c["class_name"].endswith("workers.test_numerical")
        and c["name"].startswith(
            "test_real_isolated_plane_checks_complete_frozen_policy_and_points"
        )
    ]
    assert len(new_child) == 4
    initial_path = ROOT / ".pg-test/run-1bde1706328d481fba17a47ee43670ab/result.json"
    initial = json.loads(initial_path.read_text("utf-8"))
    assert initial["stopped_after_tests"] and initial["database_data_retained"]
    assert initial["test_totals"]["failures"] == 4
    second_path = ROOT / ".pg-test/run-ef395f7aa2004361ad7500bb872d13e1/result.json"
    second = json.loads(second_path.read_text("utf-8"))
    assert second["stopped_after_tests"] and second["database_data_retained"]
    assert second["test_totals"]["failures"] == 4
    records = [
        json.loads(p.read_text("utf-8")) for p in args.pytest_dir.rglob("plane-production-*.json")
    ]
    assert len(records) == 4 and all(
        r["quality"] == "passed"
        and r["child_exit_code"] == 0
        and r["component_projection"]
        and r["pagination"]
        and r["foreign_project_rejected"]
        and r["unauthorized_rejected"]
        and r["immutable_revision_unchanged"]
        for r in records
    )
    installed = {
        kind: json.loads((ROOT / name).read_text("utf-8-sig"))
        for kind, name in (
            ("base", ".pytest_cache/m20-production-installed-base.json"),
            ("full", ".pytest_cache/m20-production-installed.json"),
        )
    }
    sources = sorted((ROOT / "src/fea_backend").rglob("*.py"))
    assert len(sources) == 163
    assert all(
        r["installed_sources_equal"] == len(sources)
        and r["isolated_native_child"]
        and r["packaged_migrations_without_checkout"]
        for r in installed.values()
    )
    samples = []
    for topology in ("cst", "q4"):
        for mode in ("plane-stress", "plane-strain"):
            name = topology + "-" + mode
            model = CanonicalModel.model_validate(benchmark_model(topology, mode))
            request = PlanInput.model_validate(
                dict(
                    analysis=dict(
                        kind="linear_static",
                        case_ids=["case:1"],
                        output_fields=[
                            "nodal_translation",
                            "support_force",
                            "plane_stress",
                            "plane_strain",
                        ],
                        wall_time_seconds=60,
                        memory_mib=256,
                    ),
                    solver=dict(allowed_engines=["native-plane-2d"]),
                    settings=dict(postprocessing={}),
                )
            )
            source_path, request_path = (
                HERE / (name + ".model.json"),
                HERE / (name + ".request.json"),
            )
            save(source_path.name, model.model_dump(mode="json"))
            save(request_path.name, request.model_dump(mode="json"))
            completed = subprocess.run(
                [
                    str(args.runtime_python.resolve()),
                    "-I",
                    "-m",
                    "fea_backend.cli",
                    "solve-model",
                    str(source_path),
                    "--request",
                    str(request_path),
                    "--engine",
                    "native-plane-2d",
                    "--normalize",
                    "--revision-id",
                    str(UUID(int=20)),
                    "--attempt-id",
                    str(UUID(int=120)),
                ],
                capture_output=True,
                text=True,
                timeout=60,
            )
            assert completed.returncode == 0, completed.stdout + completed.stderr
            bundle = ResultBundle.model_validate_json(completed.stdout)
            assert bundle.quality == "passed"
            for row in bundle.fields:
                if row.field == "plane_stress":
                    assert math.isclose(row.components[0], 1200, rel_tol=3e-11, abs_tol=1e-7)
                    assert math.isclose(
                        row.components[3],
                        360 if mode == "plane-strain" else 0,
                        rel_tol=3e-11,
                        abs_tol=1e-7,
                    )
                if row.field == "plane_strain":
                    assert row.unit == "1"
            output = HERE / (name + ".bundle.json")
            save(output.name, bundle.model_dump(mode="json"))
            samples.append(
                dict(
                    name=name,
                    source_checksum=digest(source_path),
                    request_checksum=digest(request_path),
                    bundle_checksum=digest(output),
                    quality=bundle.quality,
                    field_rows=len(bundle.fields),
                    database_published=False,
                    execution="actual installed CLI frozen plan and shared normalizer",
                )
            )
    report = verification_report(NativePlaneAdapter())
    save("verification.json", report)
    tree = hashlib.sha256()
    for path in sources:
        tree.update(
            path.relative_to(ROOT / "src/fea_backend").as_posix().encode()
            + b"\0"
            + path.read_bytes()
            + b"\0"
        )
    openapi_path = ROOT / "contracts/openapi.json"
    save(
        "acceptance.json",
        dict(
            substage="M20 pure-plane production execution",
            module_status="PARTIAL",
            substage_status="READY_FOR_REVIEW",
            ordinary=ordinary,
            postgres=dict(
                **database,
                scope=(
                    "selected plane production, frozen loads/quality, native plans, "
                    "shared postprocessing, all HTTP jobs and Workers"
                ),
                full_database_suite=False,
                browser_run=False,
                collected=254,
                selected=65,
                deselected=189,
                browser_cases_not_collected=2,
            ),
            postgres_run=str(run.relative_to(ROOT)).replace("\\", "/"),
            postgres_receipt_checksum=digest(run / "result.json"),
            successful_database_data_removed=True,
            database_observations=records,
            installed=installed,
            frontend=node_receipt(ROOT / ".pytest_cache/m20-production-frontend.log", 70),
            api_examples=node_receipt(ROOT / ".pytest_cache/m20-production-api-example.log", 5),
            local_build_log_checksum=digest(ROOT / ".pytest_cache/m20-production-build.log"),
            source_files=len(sources),
            verification_sources={
                name: digest(ROOT / name)
                for name in (
                    "tests/numerical/plane2d/test_production.py",
                    "tests/reliability/workers/test_numerical.py",
                    "tests/integration/db/test_plane_production.py",
                )
            },
            source_tree_hash="sha256:" + tree.hexdigest(),
            source_hash_algorithm="sorted package-relative POSIX path + NUL + bytes + NUL",
            solver_implementation_hash=solver_hash(),
            checker_implementation_hash=checker_hash(),
            shared_postprocessor_hash=shared_hash(),
            pynite_engine_hash=digest(ROOT / "src/fea_backend/solvers/pynite_adapter/engine.py"),
            openapi_checksum=digest(openapi_path),
            http_paths=len(json.loads(openapi_path.read_text("utf-8"))["paths"]),
            domain_schemas=len(list((ROOT / "contracts").glob("*.schema.json"))),
            cli_samples=samples,
            verification_checksum=digest(HERE / "verification.json"),
            pending=[
                "mixed member/plane production recovery",
                "extra plane postprocessing combinations/envelopes",
                "Linux process isolation",
                "target cloud acceptance",
                "large async exports",
            ],
            gates=dict(G1=False, G2=False),
            historical_evidence_rewritten=False,
            initial_failed_run=dict(
                path=initial_path.relative_to(ROOT).as_posix(),
                checksum=digest(initial_path),
                totals=initial["test_totals"],
                stopped=True,
                data_retained=True,
                cause=(
                    "plane policy_hash omitted full frozen postprocessing settings; "
                    "parent correctly rejected RESULT_INTEGRITY_INVALID"
                ),
                fix="match the existing full-settings checksum; add four real isolated plane cases",
            ),
            second_failed_run=dict(
                path=second_path.relative_to(ROOT).as_posix(),
                checksum=digest(second_path),
                totals=second["test_totals"],
                stopped=True,
                data_retained=True,
                cause=(
                    "test expected 404 for a legitimate tenant owner; "
                    "fixture scopes[1] shares scopes[0] principal"
                ),
                fix=(
                    "use the actual foreign-tenant credential at scopes[2]; "
                    "authorization code unchanged"
                ),
            ),
        ),
    )
    print(
        json.dumps(
            dict(
                ordinary=ordinary["tests"],
                postgres=database["tests"],
                new_unit=len(new_unit),
                new_db=len(new_db),
                samples=len(samples),
            )
        )
    )


if __name__ == "__main__":
    main()
