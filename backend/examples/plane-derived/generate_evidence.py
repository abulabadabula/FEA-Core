"""Installed CLI derived bundles plus actual complete ordinary/scoped PG receipts."""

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
from fea_backend.postprocessing.version import implementation_hash as post_hash
from fea_backend.solvers.native.plane import implementation_hash as solver_hash
from fea_backend.solvers.native.plane_adapter import NativePlaneAdapter
from fea_backend.solvers.native.plane_mixed_verification import benchmark_mixed
from fea_backend.solvers.native.plane_verification import benchmark_model, verification_report

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
HELPERS = runpy.run_path(str(ROOT / "examples/plane-freezing/generate_evidence.py"))
digest, junit, node_receipt = (HELPERS[k] for k in ("digest", "junit", "node_receipt"))
PREFIX = "m20-derived"


def save(name, data):
    (HERE / name).write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def definitions():
    return dict(
        combinations=[
            dict(
                id="post",
                terms=[dict(case_id="case:1", factor=2), dict(case_id="case:2", factor=-1)],
            ),
            dict(id="nested", terms=[dict(case_id="post", factor=0.5)]),
            dict(
                id="zero",
                terms=[dict(case_id="case:1", factor=2), dict(case_id="case:2", factor=1)],
            ),
        ],
        envelopes=[dict(id="env", case_ids=["case:1", "case:2", "post"])],
    )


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
    assert (
        runtime["database_data_cleanup"] == "removed_after_success"
        and not runtime["database_data_retained"]
        and not (run / "data").exists()
    )
    ordinary = junit(ROOT / f".pytest_cache/{PREFIX}-ordinary.xml")
    database = junit(run / "pytest.xml")
    selection = re.search(
        r"collected (\d+) items / (\d+) deselected / (\d+) selected",
        (run / "pytest.log").read_text("utf-8"),
    )
    assert selection and tuple(map(int, selection.groups())) == (270, 229, 41)
    assert ordinary["tests"] == 955 and database["tests"] == 41
    assert (
        len([c for c in ordinary["cases"] if c["class_name"].endswith("plane2d.test_derived")])
        == 43
    )
    assert (
        len([c for c in database["cases"] if c["class_name"].endswith("test_plane_derived")]) == 6
    )
    records = [
        json.loads(p.read_text("utf-8")) for p in args.pytest_dir.rglob("plane-derived-*.json")
    ]
    assert len(records) == 6 and len({r["case"] for r in records}) == 6
    assert all(
        r["quality"] == "passed"
        and r["child_exit_code"] == 0
        and r["tensor_rows"] in {2, 4}
        and r["envelope_point_rows"] == r["tensor_rows"]
        and r["sdk_envelope_pages"]
        and r["cursor_query_replay_rejected"]
        and r["unauthorized_rejected"]
        and r["foreign_tenant_rejected"]
        and r["immutable_revision_unchanged"]
        and r["raw_case_ids"] == ["case:1", "case:2"]
        for r in records
    )
    initial = ROOT / ".pg-test/run-cc7dee9c73d24e4e94376b7187e2ee19"
    first = json.loads((initial / "result.json").read_text("utf-8"))
    assert (
        first["exit_code"] == 0
        and first["stopped_after_tests"]
        and first["database_data_cleanup"] == "removed_after_success"
    )
    assert first["test_totals"]["tests"] == 8 and first["test_totals"]["failures"] == 0
    sources = sorted((ROOT / "src/fea_backend").rglob("*.py"))
    assert len(sources) == 169
    installed = {
        kind: json.loads(
            (ROOT / f".pytest_cache/{PREFIX}-installed-{kind}.json").read_text("utf-8-sig")
        )
        for kind in ("base", "full")
    }
    assert all(
        r["installed_sources_equal"] == 169
        and r["isolated_native_child"]
        and r["packaged_migrations_without_checkout"]
        for r in installed.values()
    )
    build = ROOT / f".pytest_cache/{PREFIX}-build.log"
    assert re.search(r"\bbuilt in [\d.]+s\b", build.read_text("utf-8-sig"))
    for platform in ("windows", "linux"):
        assert "Success: no issues found in 169 source files" in (
            ROOT / f".pytest_cache/{PREFIX}-mypy-{platform}.log"
        ).read_text("utf-8-sig")
    samples = []
    for name, topology, mode, kind, release in (
        ("cst-pure-stress", "cst", "plane-stress", "", ""),
        ("q4-pure-strain", "q4", "plane-strain", "", ""),
        ("cst-frame-stress", "cst", "plane-stress", "frame2d", ""),
        ("q4-truss-strain", "q4", "plane-strain", "truss2d", ""),
        ("single-release", "q4", "plane-stress", "frame2d", "one"),
        ("double-release", "q4", "plane-stress", "frame2d", "both"),
    ):
        value = (
            benchmark_mixed(topology, mode, kind, release)
            if kind
            else benchmark_model(topology, mode)
        )
        value["load_cases"].append(
            dict(id="case:2", kind="linear_static", patterns=[dict(pattern_id="p", factor=-2)])
        )
        model = CanonicalModel.model_validate(value)
        outputs = ["nodal_translation", "support_force", "plane_stress", "plane_strain"]
        if kind:
            outputs += ["nodal_rotation", "support_moment", "member_force", "member_displacement"]
        request = PlanInput.model_validate(
            dict(
                analysis=dict(
                    kind="linear_static",
                    case_ids=["case:1", "case:2"],
                    output_fields=outputs,
                    wall_time_seconds=60,
                    memory_mib=256,
                ),
                solver=dict(allowed_engines=["native-plane-2d"]),
                settings=dict(
                    solver_options=[dict(name="member_stations", value=5)],
                    postprocessing=definitions(),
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
                str(UUID(int=123)),
            ],
            capture_output=True,
            text=True,
            timeout=90,
        )
        assert completed.returncode == 0, completed.stdout + completed.stderr
        bundle = ResultBundle.model_validate_json(completed.stdout)
        assert bundle.quality == "passed" and bundle.normalization.summary.case_ids == (
            "case:1",
            "case:2",
            "post",
            "nested",
            "zero",
        )
        midpoint_checked = not bool(release)
        for row in bundle.fields:
            if row.case_id != "post":
                continue
            if row.field == "plane_stress":
                assert row.basis == "linear_combination_at_integration_points_global_XY"
                assert math.isclose(
                    row.components[0], 0 if release else 4800, rel_tol=3e-11, abs_tol=1e-7
                )
                assert math.isclose(
                    row.components[3],
                    1440 if mode == "plane-strain" and not release else 0,
                    rel_tol=3e-11,
                    abs_tol=1e-7,
                )
            if row.field == "member_force" and not release:
                assert math.isclose(
                    row.components[0],
                    4 * (10.92 if mode == "plane-strain" else 12),
                    rel_tol=3e-11,
                    abs_tol=1e-7,
                )
            if (
                row.field == "member_displacement"
                and release
                and row.station is not None
                and math.isclose(row.station, 0.5, rel_tol=0, abs_tol=1e-12)
            ):
                expected = -4000 / (200e9 * 1e-5) * (5 / 384 if release == "both" else 1 / 192)
                assert math.isclose(row.components[1], expected, rel_tol=3e-11, abs_tol=1e-12)
                midpoint_checked = True
        assert midpoint_checked
        envelope = [
            e
            for e in bundle.normalization.envelopes
            if e.field == "plane_stress" and e.component == "SXX"
        ]
        assert len(envelope) == (2 if topology == "cst" else 4)
        for e in envelope:
            assert e.point_index is not None and e.coordinates is not None
            assert e.point_index == e.minimum.point_index == e.maximum.point_index
            assert math.isclose(e.minimum.value, 0 if release else -2400, abs_tol=1e-7)
            assert math.isclose(e.maximum.value, 0 if release else 4800, abs_tol=1e-7)
        save(name + ".bundle.json", bundle.model_dump(mode="json"))
        samples.append(
            dict(
                name=name,
                source_checksum=digest(HERE / (name + ".model.json")),
                request_checksum=digest(HERE / (name + ".request.json")),
                bundle_checksum=digest(HERE / (name + ".bundle.json")),
                quality=bundle.quality,
                field_rows=len(bundle.fields),
                envelope_components=len(bundle.normalization.envelopes),
                database_published=False,
                execution="actual installed CLI frozen plan/shared derived normalization",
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
            substage="M20 derived plane/mixed static combinations and point envelopes",
            module_status="READY_FOR_REVIEW",
            substage_status="READY_FOR_REVIEW",
            ordinary=ordinary,
            postgres=dict(
                **database,
                collected=270,
                selected=41,
                deselected=229,
                browser_cases_not_collected=2,
                full_database_suite=False,
                browser_run=False,
                scope=(
                    "derived/pure/mixed plane publication; SDK via actual ASGI service; "
                    "frozen policy and all existing Worker cases"
                ),
            ),
            postgres_run=run.relative_to(ROOT).as_posix(),
            postgres_receipt_checksum=digest(run / "result.json"),
            successful_database_data_removed=True,
            early_scoped_postgres_run=initial.relative_to(ROOT).as_posix(),
            early_scoped_receipt_checksum=digest(initial / "result.json"),
            early_scoped_role=(
                "8 targeted successes before final SDK ASGI assertions; "
                "not final full-scope evidence"
            ),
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
                    "tests/numerical/plane2d/test_derived.py",
                    "tests/integration/db/test_plane_derived.py",
                    "tests/integration/db/test_plane_mixed_production.py",
                    "tests/integration/db/test_plane_production.py",
                    "tests/numerical/plane2d/test_production.py",
                    "tests/numerical/plane2d/test_mixed_production.py",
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
            remaining_outside_M20=[
                "M22 moment-transferring joints/general MPC",
                "Linux actual isolation and target cloud acceptance",
                "M24 user-owned 3D integration deferred",
            ],
            gate_G1=False,
            gate_G2=False,
        ),
    )


if __name__ == "__main__":
    main()
