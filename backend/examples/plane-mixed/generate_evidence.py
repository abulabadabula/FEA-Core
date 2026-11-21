"""Installed offline mixed solves/checks and explicitly scoped real database acceptance."""

import argparse
import hashlib
import json
import math
import re
import runpy
import subprocess
from pathlib import Path
from uuid import UUID

from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.plane import (
    PlaneCheckResult,
    PlaneCheckSettings,
    PlaneSolveRequest,
    PlaneSolveResult,
)
from fea_backend.postprocessing.plane import checker_hash
from fea_backend.postprocessing.version import implementation_hash as shared_hash
from fea_backend.solvers.native.plane import implementation_hash as solver_hash

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
HELPERS = runpy.run_path(str(ROOT / "examples/plane-freezing/generate_evidence.py"))
digest, junit, node_receipt = (HELPERS[n] for n in ("digest", "junit", "node_receipt"))


def save(name, value):
    (HERE / name).write_text(
        json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def model(topology, mode, kind, release=None):
    document = json.loads(
        (ROOT / f"examples/plane-production/{topology}-{mode}.model.json").read_text("utf-8")
    )
    section = dict(id="section:member", kind=kind, material_id="m", A=0.01)
    if kind == "frame2d":
        section["Iz"] = 1e-5
    document["sections"].append(section)
    member = dict(id="member", kind=kind, node_ids=["a", "b"], section_id="section:member")
    document["elements"].append(member)
    if release:
        member.update(
            node_ids=["c", "tip"],
            releases_i=["RZ"] if release == "double" else [],
            releases_j=["RZ"],
        )
        document["nodes"].append(dict(id="tip", coordinates=[2, 1, 0]))
        document["supports"] = [
            dict(
                node_id=n["id"],
                fixed_dofs=["UX", "UY"] + (["RZ"] if n["id"] in {"c", "tip"} else []),
            )
            for n in document["nodes"]
        ]
        document["loads"] = [
            dict(
                id="q",
                kind="uniform_frame",
                pattern_id="p",
                target_id="member",
                coordinate_system="local",
                value=[0, -1000, 0],
            )
        ]
    else:
        if kind == "frame2d":
            document["supports"].extend([dict(node_id=n, fixed_dofs=["RZ"]) for n in ("a", "b")])
        document["loads"].append(
            dict(
                id="member-tip",
                kind="nodal",
                pattern_id="p",
                target_id="b",
                force=[12 * (0.91 if mode == "plane-strain" else 1), 0, 0],
                moment=[0, 0, 0],
            )
        )
    return CanonicalModel.model_validate(document)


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
    assert (
        runtime["database_data_cleanup"] == "removed_after_success"
        and not runtime["database_data_retained"]
    )
    assert not (run / "data").exists()
    ordinary = junit(ROOT / ".pytest_cache/m20-mixed-ordinary.xml")
    database = junit(run / "pytest.xml")
    units = [c for c in ordinary["cases"] if c["class_name"].endswith("plane2d.test_mixed_quality")]
    db = [c for c in database["cases"] if c["class_name"].endswith("test_plane_mixed")]
    assert ordinary["tests"] == 885 and len(units) == 47 and len(db) == 4
    selection = re.search(
        r"collected (\d+) items / (\d+) deselected / (\d+) selected",
        (run / "pytest.log").read_text("utf-8"),
    )
    assert (
        selection
        and tuple(map(int, selection.groups())) == (258, 229, 29)
        and database["tests"] == 29
    )
    records = [
        json.loads(p.read_text("utf-8")) for p in args.pytest_dir.rglob("plane-mixed-*.json")
    ]
    assert len(records) == 4 and all(
        r["quality"] == "passed"
        and r["tampered_quality"] == "failed"
        and r["immutable_revision_unchanged"]
        and r["foreign_tenant_rejected"]
        and not r["production_mixed_enabled"]
        for r in records
    )
    installed = {
        k: json.loads((ROOT / f".pytest_cache/m20-mixed-installed-{k}.json").read_text("utf-8-sig"))
        for k in ("base", "full")
    }
    sources = sorted((ROOT / "src/fea_backend").rglob("*.py"))
    assert len(sources) == 165 and all(
        r["installed_sources_equal"] == 165
        and r["isolated_native_child"]
        and r["packaged_migrations_without_checkout"]
        for r in installed.values()
    )
    assert re.search(
        r"\bbuilt in [\d.]+s\b", (ROOT / ".pytest_cache/m20-mixed-build.log").read_text("utf-8-sig")
    )
    settings = PlaneCheckSettings(allow_mixed=True)
    save("settings.json", settings.model_dump(mode="json"))
    settings_path = HERE / "settings.json"

    def cli(*arguments):
        completed = subprocess.run(
            [str(args.runtime_python.resolve()), "-I", "-m", "fea_backend.cli", *arguments],
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert completed.returncode == 0, completed.stdout + completed.stderr
        return completed.stdout

    samples = []
    for topology, mode, kind, release in (
        ("cst", "plane-stress", "frame2d", None),
        ("q4", "plane-strain", "frame2d", None),
        ("cst", "plane-strain", "truss2d", None),
        ("q4", "plane-stress", "truss2d", None),
        ("q4", "plane-stress", "frame2d", "single"),
        ("q4", "plane-stress", "frame2d", "double"),
    ):
        member_name = "frame" if kind == "frame2d" else "truss"
        example_name = release + "-release" if release else mode
        name = f"{topology}-{member_name}-{example_name}"
        request = PlaneSolveRequest(
            model=model(topology, mode, kind, release), revision_id=UUID(int=20), member_stations=5
        )
        request_path = HERE / (name + ".request.json")
        result_path = HERE / (name + ".result.json")
        save(request_path.name, request.model_dump(mode="json"))
        raw = PlaneSolveResult.model_validate_json(cli("plane-solve", str(request_path)))
        save(result_path.name, raw.model_dump(mode="json"))
        checked = PlaneCheckResult.model_validate_json(
            cli(
                "plane-check",
                str(request_path),
                "--result",
                str(result_path),
                "--settings",
                str(settings_path),
            )
        )
        assert checked.quality.status == "passed" and not checked.publication_ready
        member = raw.members[0].cases[0]
        expected = (
            (-1000 / (200e9 * 1e-5) * (5 / 384 if release == "double" else 1 / 192))
            if release
            else 12 * (0.91 if mode == "plane-strain" else 1)
        )
        actual = (
            member.samples[2].transverse_displacement if release else member.samples[-1].axial_force
        )
        assert math.isclose(actual, expected, rel_tol=3e-11, abs_tol=1e-12)
        check_path = HERE / (name + ".check.json")
        save(check_path.name, checked.model_dump(mode="json"))
        samples.append(
            dict(
                name=name,
                request_checksum=digest(request_path),
                result_checksum=digest(result_path),
                check_checksum=digest(check_path),
                quality=checked.quality.status,
                independent_observed=actual,
                independent_expected=expected,
                production_published=False,
            )
        )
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
            module="M20",
            substage="offline mixed member recovery and independent quality",
            module_status="PARTIAL",
            substage_status="READY_FOR_REVIEW",
            ordinary=ordinary,
            postgres=dict(
                **database,
                collected=258,
                selected=29,
                deselected=229,
                browser_cases_not_collected=2,
                full_database_suite=False,
                browser_run=False,
            ),
            postgres_run=run.relative_to(ROOT).as_posix(),
            postgres_receipt_checksum=digest(run / "result.json"),
            successful_database_data_removed=True,
            database_observations=records,
            installed=installed,
            frontend=node_receipt(ROOT / ".pytest_cache/m20-mixed-frontend.log", 70),
            api_examples=node_receipt(ROOT / ".pytest_cache/m20-mixed-api-example.log", 5),
            local_build_log_checksum=digest(ROOT / ".pytest_cache/m20-mixed-build.log"),
            source_files=len(sources),
            source_tree_hash="sha256:" + tree.hexdigest(),
            source_hash_algorithm="sorted package-relative POSIX path + NUL + bytes + NUL",
            solver_implementation_hash=solver_hash(),
            checker_implementation_hash=checker_hash(),
            shared_postprocessor_hash=shared_hash(),
            pynite_engine_hash=digest(ROOT / "src/fea_backend/solvers/pynite_adapter/engine.py"),
            openapi_checksum=digest(ROOT / "contracts/openapi.json"),
            domain_schemas=len(list((ROOT / "contracts").glob("*.schema.json"))),
            http_paths=len(
                json.loads((ROOT / "contracts/openapi.json").read_text("utf-8"))["paths"]
            ),
            verification_sources={
                n: digest(ROOT / n)
                for n in (
                    "tests/numerical/plane2d/test_mixed_quality.py",
                    "tests/integration/db/test_plane_mixed.py",
                )
            },
            cli_samples=samples,
            production_mixed_enabled=False,
            publication_ready=False,
            pending=[
                "mixed shared ResultBundle normalization and production adapter/Worker publication",
                "extra plane postprocessing combinations/envelopes",
                "M22 rigid joints",
                "Linux isolation",
                "target cloud acceptance",
            ],
            gates=dict(G1=False, G2=False),
            historical_evidence_rewritten=False,
        ),
    )
    print(
        json.dumps(
            dict(
                ordinary=ordinary["tests"],
                postgres=database["tests"],
                new_unit=len(units),
                new_db=len(db),
                samples=len(samples),
            )
        )
    )


if __name__ == "__main__":
    main()
