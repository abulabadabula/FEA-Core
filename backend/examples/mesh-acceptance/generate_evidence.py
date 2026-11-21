"""Verify M21's bounded planar scope against current code and real test receipts."""

import argparse
import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from uuid import UUID
from xml.etree import ElementTree

from fea_backend.domain.execution import SolveContext
from fea_backend.domain.mesh import MESH_PROFILES, MeshCapabilities, MeshRequest
from fea_backend.domain.plane import PlaneCheckSettings, PlaneSolveRequest
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.postprocessing.plane import check_plane
from fea_backend.preprocessing.meshing import build_mesh, implementation_hash
from fea_backend.solvers.native.plane import solve_plane
from fea_backend.solvers.native.plane_mixed_verification import benchmark_mixed
from fea_backend.solvers.native.plane_verification import benchmark_model

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
CHECKS = {
    "S1-simple-domains": (
        "test_discovered_profiles_execute_their_advertised_topologies",
        "test_generated_concave_union_of_rectangles_is_supported_without_filling_the_void",
    ),
    "S2-quality-and-rejection": (
        "test_scale_aware_area_and_shape_metrics",
        "test_invalid_geometry_and_ambiguous_ids_never_produce_mesh",
        "test_explicit_concave_union_valid_but_hole_not_enabled",
        "test_nonplanar_source_is_rejected_at_canonical_request_boundary",
        "test_finite_coordinates_that_overflow_geometry_return_source_diagnostics",
    ),
    "S3-compatible-boundaries": (
        "test_member_on_shared_interface_and_across_multiple_region_edges",
        "test_source_member_breakpoints_and_point_moment_are_retained",
        "test_releases_only_original_outer_ends_and_distributed_intensity",
    ),
    "S4-source-FE-render-and-results": (
        "test_explicit_element_metrics_render_namespace_and_bidirectional_maps",
        "test_frozen_plan_maps_original_member_stations_and_retains_both_sides",
        "test_original_member_signed_envelopes_keep_child_and_left_right_identity",
    ),
    "S5-determinism-artifacts-and-frozen-plans": (
        "test_determinism_cache_controls_negative_zero_and_source_immutability",
        "test_resolver_checks_external_source_and_replays_self_hashed_mesh",
        "test_real_sdk_mesh_plan_consumes_original_revision_and_frozen_input",
        "test_mesh_read_revocation_at_publication_fence_cannot_publish_result",
        "test_real_profile_discovery_and_range_rejection_without_artifact",
        "test_source_jsonb_projection_preserves_numeric_values_and_json_types",
        "test_publish_preconditions",
        "test_stale_draft_etag_rejects_publish_and_preserves_new_edit",
        "test_concurrent_publish_single_head_no_orphan_and_recoverable_draft",
    ),
    "A4-independent-refinement-and-mechanics": (
        "test_generated_body_force_refinement_converges_to_independent_quadratic_solution",
        "test_explicit_mesh_mapping_preserves_m20_body_force_convergence",
        "test_split_member_subsystem_against_independent_euler_bernoulli",
    ),
}


def tree(root: Path) -> tuple[list[str], str]:
    names = sorted(p.relative_to(root).as_posix() for p in root.rglob("*.py"))
    return names, digest(
        b"".join(n.encode() + b"\0" + (root / n).read_bytes() + b"\0" for n in names)
    )


def junit(path: Path) -> tuple[dict, list[dict]]:
    root = ElementTree.parse(path).getroot()
    cases = [
        {"name": t.get("name", ""), "class": t.get("classname", "")} for t in root.iter("testcase")
    ]
    if not cases or any(list(root.iter(tag)) for tag in ("failure", "error", "skipped")):
        raise RuntimeError(f"A complete, successful receipt is required: {path}")
    return dict(
        tests=len(cases),
        failures=0,
        errors=0,
        skipped=0,
        seconds=sum(float(t.get("time", "0")) for t in root.iter("testsuite")),
        checksum=digest(path.read_bytes()),
    ), cases


def replays() -> list[dict]:
    records = []
    for profile in MESH_PROFILES:
        for mode in ("plane-stress", "plane-strain"):
            for topology in ("plane3", "plane4"):
                for kind in ("", *profile.member_kinds):
                    source_topology = (
                        "cst" if profile.generator == "explicit" and topology == "plane3" else "q4"
                    )
                    value = (
                        benchmark_mixed(source_topology, mode, kind)
                        if kind
                        else benchmark_model(source_topology, mode)
                    )
                    value["loads"].append(
                        dict(
                            id="left",
                            kind="edge_traction",
                            pattern_id="p",
                            target_id="e:1" if source_topology == "cst" else "e:0",
                            edge=2 if source_topology == "cst" else 3,
                            coordinate_system="global",
                            value=[-1200, 0, 0],
                        )
                    )
                    if kind:
                        value["loads"].append(
                            dict(
                                id="balance",
                                kind="nodal",
                                pattern_id="p",
                                target_id="a",
                                force=[-12 * (0.91 if mode == "plane-strain" else 1), 0, 0],
                                moment=[0, 0, 0],
                            )
                        )
                        if profile.subdivides_members:
                            value["nodes"].append(dict(id="mid", coordinates=[0.3, 0, 0]))
                    settings = dict(
                        generator=profile.generator, generator_version=profile.generator_version
                    )
                    if profile.target_size_required:
                        settings.update(
                            target_size_m=0.5, generation=dict(output_topology=topology)
                        )
                    req = MeshRequest.model_validate(
                        dict(
                            model=value,
                            revision_id=str(UUID(int=21900 + len(records))),
                            settings=settings,
                        )
                    )
                    before = req.model.model_dump_json()
                    mesh = build_mesh(req).mesh
                    if mesh is None:
                        raise RuntimeError("Advertised profile did not generate a valid mesh")
                    actual = mesh.generation.generated_model if mesh.generation else req.model
                    solve_request = PlaneSolveRequest(
                        model=actual, revision_id=req.revision_id, compiler=mesh.compiler_settings
                    )
                    raw = solve_plane(solve_request)
                    checked = check_plane(
                        solve_request, raw, PlaneCheckSettings(allow_mixed=bool(kind))
                    )
                    if (
                        checked.quality.status != "passed"
                        or raw.compiled_hash != mesh.compiled_hash
                    ):
                        raise RuntimeError("Replay failed independent quality or compiled binding")
                    sigma_zz = 360 if mode == "plane-strain" else 0
                    plane_error = max(
                        abs(a - b)
                        for e in raw.plane_elements
                        for p in e.points
                        for a, b in zip(
                            (*p.stress, p.sigma_zz), (1200, 0, 0, sigma_zz), strict=True
                        )
                    )
                    expected_axial = 12 * (0.91 if mode == "plane-strain" else 1)
                    member_error = max(
                        (
                            abs(s.axial_force - expected_axial)
                            for m in raw.members
                            for c in m.cases
                            for s in c.samples
                        ),
                        default=0.0,
                    )
                    if (
                        not math.isfinite(plane_error + member_error)
                        or plane_error > 2e-7
                        or member_error > 2e-8
                    ):
                        raise RuntimeError("Replay differs from the independent affine reference")
                    if req.model.model_dump_json() != before or mesh.revision_hash != content_hash(
                        req.model
                    ):
                        raise RuntimeError("Replay changed source geometry")
                    label = (
                        f"{profile.generator_version.split('/')[0]}-{topology}-"
                        f"{mode}-{kind or 'pure'}"
                    )
                    for suffix, data in (("request", req), ("mesh", mesh), ("raw", raw)):
                        (HERE / f"{label}.{suffix}.json").write_text(
                            data.model_dump_json(indent=2) + "\n", encoding="utf-8"
                        )
                    records.append(
                        dict(
                            label=label,
                            profile=profile.generator_version,
                            topology=topology,
                            mode=mode,
                            member_kind=kind or None,
                            source_hash=mesh.revision_hash,
                            analysis_hash=raw.revision_hash,
                            compiled_hash=raw.compiled_hash,
                            mesh_hash=mesh.mesh_hash,
                            expected_stress_pa=[1200, 0, 0, sigma_zz],
                            stress_component_names=["SXX", "SYY", "TXY", "SZZ"],
                            plane_coordinate_system="global_XY",
                            maximum_stress_error_pa=plane_error,
                            expected_axial_force_n=expected_axial if kind else None,
                            maximum_axial_error_n=member_error,
                            quality="passed",
                            execution="direct_offline",
                        )
                    )
    return records


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pg-run-dir", type=Path, required=True)
    parser.add_argument("--pytest-dir", type=Path, required=True)
    parser.add_argument("--runtime-python", type=Path, required=True)
    args = parser.parse_args()
    ordinary_path = ROOT / ".pytest_cache/m21-acceptance-ordinary.xml"
    ordinary, cases = junit(ordinary_path)
    if (
        ordinary["tests"] < 1150
        or sum(c["class"].startswith("tests.numerical.meshing.") for c in cases) != 187
    ):
        raise RuntimeError("The complete ordinary suite and all 187 mesh cases are required")
    pg, pg_cases = junit(args.pg_run_dir / "pytest.xml")
    runner = json.loads((args.pg_run_dir / "result.json").read_text(encoding="utf-8"))
    if runner["exit_code"] != 0 or runner["timed_out"] or not runner["stopped_after_tests"]:
        raise RuntimeError("Real PostgreSQL must have passed and stopped")
    for name, count in (
        ("test_mesh_plans", 20),
        ("test_meshing", 8),
        ("test_mesh_generation", 6),
        ("test_mesh_acceptance", 6),
        ("test_publication", 28),
    ):
        if sum(c["class"].endswith(name) for c in pg_cases) != count:
            raise RuntimeError(f"Incomplete database acceptance: {name}")
    matrix = []
    for requirement, prefixes in CHECKS.items():
        for prefix in prefixes:
            if not any(c["name"].startswith(prefix) for c in (*cases, *pg_cases)):
                raise RuntimeError(f"Required test is absent: {prefix}")
        matrix.append(
            dict(
                requirement=requirement,
                status="verified",
                tests=[
                    c for c in (*cases, *pg_cases) if any(c["name"].startswith(p) for p in prefixes)
                ],
            )
        )
    matrix.append(
        dict(
            requirement="S6-external-mesher",
            status="not_applicable",
            reason="Only in-process stdlib meshing; no external mesher dependency",
        )
    )
    names, source_hash = tree(ROOT / "src/fea_backend")
    code = (
        "import pathlib,fea_backend,hashlib,json,sys; r=pathlib.Path(fea_backend.__file__).parent; "
        "p=json.load(sys.stdin); print(json.dumps([len(p),'sha256:'+hashlib.sha256(b''.join("
        "n.encode()+b'\\0'+(r/n).read_bytes()+b'\\0' for n in p)).hexdigest()]))"
    )
    installed = json.loads(
        subprocess.check_output(
            [str(args.runtime_python.resolve()), "-I", "-c", code],
            input=json.dumps(names),
            text=True,
            encoding="utf-8",
        )
    )
    if installed != [len(names), source_hash]:
        raise RuntimeError("Installed application sources differ from current source")
    verification = {}
    for target in ("win", "linux"):
        log = ROOT / f".pytest_cache/m21-acceptance-mypy-{target}.log"
        if f"Success: no issues found in {len(names)} source files" not in log.read_text(
            encoding="utf-8"
        ):
            raise RuntimeError("Current strict types are required")
        verification[log.name] = digest(log.read_bytes())
    for kind, expected in (("frontend", 70), ("api", 5)):
        log = ROOT / f".pytest_cache/m21-acceptance-{kind}.log"
        data = log.read_text(encoding="utf-8")
        counts = {
            key: int(re.findall(rf"(?m)^.*\b{key} (\d+)\s*$", data)[-1])
            for key in ("tests", "pass", "fail", "skipped")
        }
        if counts != dict(tests=expected, **{"pass": expected}, fail=0, skipped=0):
            raise RuntimeError("Client protocol regression did not pass")
        verification[kind] = counts
    smoke = {
        p: json.loads(
            (ROOT / f".pytest_cache/m21-acceptance-installed-{p}.json").read_text(encoding="utf-8")
        )
        for p in ("base", "full")
    }
    if any(
        s["installed_sources_equal"] != len(names) or not s["packaged_migrations_without_checkout"]
        for s in smoke.values()
    ):
        raise RuntimeError("Actual offline installations are required")
    if "built in" not in (ROOT / ".pytest_cache/m21-acceptance-build.log").read_text(
        encoding="utf-8"
    ):
        raise RuntimeError("Actual frontend build is required")
    pin = implementation_hash()
    copied = []
    for pattern, count in (
        ("mesh-plan-*.context.json", 6),
        ("mesh-plan-*.observation.json", 6),
        ("boundary-observed-*.json", 4),
        ("acceptance-range-*.json", 6),
    ):
        files = list(args.pytest_dir.rglob(pattern))
        if len(files) != count:
            raise RuntimeError(f"Missing actual database observations: {pattern}")
        for path in files:
            if pattern.endswith("context.json"):
                context = SolveContext.model_validate_json(path.read_bytes())
                if context.mesh is None or context.mesh.implementation_hash != pin:
                    raise RuntimeError("Captured mesh context uses a different implementation")
            elif pattern.startswith("boundary"):
                if (
                    json.loads(path.read_text(encoding="utf-8"))["plan"]["execution"]["mesh"][
                        "implementation_hash"
                    ]
                    != pin
                ):
                    raise RuntimeError(
                        "Boundary Worker observation uses a different implementation"
                    )
            elif pattern.startswith("acceptance"):
                if (
                    json.loads(path.read_text(encoding="utf-8"))["quality"]["implementation_hash"]
                    != pin
                ):
                    raise RuntimeError("Numeric-range observation uses a different implementation")
            shutil.copyfile(path, HERE / path.name)
            copied.append(path.name)
    for source, target in (
        (ordinary_path, "ordinary.xml"),
        (args.pg_run_dir / "pytest.xml", "postgres.xml"),
        (args.pg_run_dir / "result.json", "postgres-result.json"),
    ):
        shutil.copyfile(source, HERE / target)
    caps = MeshCapabilities(implementation_hash=pin, profiles=MESH_PROFILES)
    (HERE / "capabilities.json").write_text(caps.model_dump_json(indent=2) + "\n", encoding="utf-8")
    observations = replays()
    engine_hash = digest((ROOT / "src/fea_backend/solvers/pynite_adapter/engine.py").read_bytes())
    if engine_hash != "sha256:7b050c07d18cb63c3ed6e6fcc3b7e833233a12e5b9465a9e47d0b73b224176f4":
        raise RuntimeError("Pynite engine was changed")
    record = dict(
        module="M21",
        status="READY_FOR_REVIEW",
        scope="bounded_2d_planar_meshes",
        date="2026-10-27",
        sources=len(names),
        source_tree_hash=source_hash,
        installed_source_hash=installed[1],
        ordinary=ordinary,
        postgres=pg,
        postgres_run=args.pg_run_dir.name,
        matrix=matrix,
        capabilities=caps.model_dump(mode="json"),
        offline_replays=observations,
        database_observations=copied,
        installed_smoke=smoke,
        verification=verification,
        test_tree_hash=tree(ROOT / "tests")[1],
        lock_hash=digest((ROOT / "uv.lock").read_bytes()),
        pynite_engine_hash=engine_hash,
        schemas=len(list((ROOT / "contracts").glob("*.schema.json"))),
        openapi_hash=digest((ROOT / "contracts/openapi.json").read_bytes()),
        frontend_contract_hash=digest(
            (ROOT.parent / "frontend/src/lib/backend/contracts.ts").read_bytes()
        ),
        limitations=[
            "No holes, arbitrary CAD, embedded members or 3D shell mesh generation",
            "M22 MPC not started; M24 own 3D deferred",
            "Actual Linux isolation/cloud not tested",
            "Full database/TCP/browser suite not rerun",
            "Historical Windows native crash root cause unconfirmed",
        ],
        process_history=dict(
            first_pg_run="run-3e5102e0c5824b7bbb5e29199e4181d3",
            first_pg_result=(
                "Six failures at existing publication JSONB numeric comparison; data/logs retained"
            ),
            fixed_targeted_pg_run="run-e819395d42434fd0b0dea3dc8f5bcfea",
            fixed_targeted_pg_tests=6,
            first_combined_pg_run="run-2b6b4c1cedfc439496e6b97e44a9b3d2",
            first_combined_pg_result=(
                "67 passed, one existing Worker case returned None after "
                "2128.315 seconds; another took 679.745 seconds; data retained"
            ),
            first_combined_timing_evidence=(
                "Kernel-Power Connected Standby events align with the long interval; "
                "see standby-events.json; exact worker lease-return path not traced"
            ),
            publication_safeguards=(
                "Original bytes, source profile, ETag, branch/base and authorization retained"
            ),
        ),
    )
    record["files"] = {
        p.name: digest(p.read_bytes())
        for p in sorted(HERE.iterdir())
        if p.is_file() and p.name != "acceptance.json"
    }
    (HERE / "acceptance.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            dict(
                sources=len(names),
                ordinary=ordinary["tests"],
                postgres=pg["tests"],
                replays=len(observations),
            )
        )
    )


if __name__ == "__main__":
    main()
