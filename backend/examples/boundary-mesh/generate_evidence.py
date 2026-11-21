"""Save reproducible boundary inputs and verified real-test receipts, offline."""

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path
from uuid import UUID
from xml.etree import ElementTree

from fea_backend.domain.mesh import MeshRequest
from fea_backend.domain.serialization import digest
from fea_backend.preprocessing.meshing import build_mesh
from fea_backend.solvers.native.plane_mixed_verification import benchmark_mixed

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent


def tree_hash(root: Path) -> tuple[int, str]:
    paths = sorted(root.rglob("*.py"), key=lambda p: p.relative_to(root).as_posix())
    return len(paths), digest(
        b"".join(
            p.relative_to(root).as_posix().encode() + b"\0" + p.read_bytes() + b"\0" for p in paths
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pg-run-dir", type=Path, required=True)
    parser.add_argument("--pytest-dir", type=Path, required=True)
    parser.add_argument("--runtime-python", type=Path, required=True)
    args = parser.parse_args()
    pg = json.loads((args.pg_run_dir / "result.json").read_text(encoding="utf-8"))
    totals = pg["test_totals"]
    if (
        pg["exit_code"] != 0
        or pg["timed_out"]
        or not pg["stopped_after_tests"]
        or totals["tests"] < 20
        or any(totals[k] for k in ("failures", "errors", "skipped"))
    ):
        raise RuntimeError("Successful complete real mesh-plan tests are required")
    pg_tests = list(ElementTree.parse(args.pg_run_dir / "pytest.xml").getroot().iter("testcase"))
    if sum(t.get("classname", "").endswith("test_mesh_plans") for t in pg_tests) != 20:
        raise RuntimeError("All 20 real mesh-plan cases are required")
    ordinary = ROOT / ".pytest_cache/m21-boundary-ordinary.xml"
    suites = ElementTree.parse(ordinary).getroot()
    tests = list(suites.iter("testcase"))
    if not tests or any(list(suites.iter(tag)) for tag in ("failure", "error", "skipped")):
        raise RuntimeError("Successful complete ordinary tests are required")
    boundary = [t for t in tests if t.get("classname", "").endswith("test_boundary")]
    if len(boundary) != 51:
        raise RuntimeError("All 51 boundary tests are required")
    shutil.copyfile(ordinary, HERE / "ordinary.xml")
    shutil.copyfile(args.pg_run_dir / "pytest.xml", HERE / "postgres.xml")
    shutil.copyfile(args.pg_run_dir / "result.json", HERE / "postgres-result.json")
    count, source_hash = tree_hash(ROOT / "src/fea_backend")
    source_names = sorted(
        p.relative_to(ROOT / "src/fea_backend").as_posix()
        for p in (ROOT / "src/fea_backend").rglob("*.py")
    )
    installed_script = (
        "import pathlib,fea_backend,hashlib,json,sys; "
        "r=pathlib.Path(fea_backend.__file__).parent; "
        "p=[r/n for n in json.load(sys.stdin)]; "
        "print(json.dumps([len(p),'sha256:'+hashlib.sha256(b''.join("
        "x.relative_to(r).as_posix().encode()+b'\\0'+x.read_bytes()+b'\\0' "
        "for x in p)).hexdigest()]))"
    )
    installed = json.loads(
        subprocess.check_output(
            [str(args.runtime_python.resolve()), "-I", "-c", installed_script],
            text=True,
            encoding="utf-8",
            input=json.dumps(source_names),
        )
    )
    if installed != [count, source_hash]:
        raise RuntimeError("Installed package differs from current source")
    smoke = {}
    for profile in ("base", "full"):
        smoke[profile] = json.loads(
            (ROOT / f".pytest_cache/m21-boundary-installed-{profile}.json").read_text(
                encoding="utf-8"
            )
        )
        if smoke[profile]["installed_sources_equal"] != count:
            raise RuntimeError("Installation smoke source count differs")
    for target in ("win", "linux"):
        log = (ROOT / f".pytest_cache/m21-boundary-mypy-{target}.log").read_text(encoding="utf-8")
        if f"Success: no issues found in {count} source files" not in log:
            raise RuntimeError("Current strict type check is required")
    if "All checks passed!" not in (ROOT / ".pytest_cache/m21-boundary-ruff-final.log").read_text(
        encoding="utf-8"
    ):
        raise RuntimeError("Current lint check is required")
    if "built in" not in (ROOT / ".pytest_cache/m21-boundary-build.log").read_text(
        encoding="utf-8"
    ):
        raise RuntimeError("Actual frontend build is required")
    client_tests = {}
    for label, expected in (("frontend", 70), ("api", 5)):
        log = ROOT / f".pytest_cache/m21-boundary-{label}.log"
        content = log.read_text(encoding="utf-8")
        counts = {
            key: int(re.findall(rf"(?m)^.*\b{key} (\d+)\s*$", content)[-1])
            for key in ("tests", "pass", "fail", "skipped")
        }
        if counts != dict(tests=expected, **{"pass": expected}, fail=0, skipped=0):
            raise RuntimeError(f"Incomplete {label} client checks")
        client_tests[label] = counts
    value = benchmark_mixed("q4", "plane-stress")
    value["nodes"].append(dict(id="mid", coordinates=[0.3, 0, 0]))
    value["loads"].extend(
        [
            dict(
                id="left",
                kind="edge_traction",
                pattern_id="p",
                target_id="e:0",
                edge=3,
                coordinate_system="global",
                value=[-1200, 0, 0],
            ),
            dict(
                id="balance",
                kind="nodal",
                pattern_id="p",
                target_id="a",
                force=[-12, 0, 0],
                moment=[0, 0, 0],
            ),
        ]
    )
    request = MeshRequest.model_validate(
        dict(
            model=value,
            revision_id=str(UUID(int=217)),
            settings=dict(
                generator="generate", generator_version="structured-boundary/1", target_size_m=0.25
            ),
        )
    )
    result = build_mesh(request)
    if result.mesh is None:
        raise RuntimeError(result.quality)
    (HERE / "request.json").write_text(request.model_dump_json(indent=2) + "\n", encoding="utf-8")
    (HERE / "mesh.json").write_text(result.mesh.model_dump_json(indent=2) + "\n", encoding="utf-8")
    observations = []
    for kind in ("frame2d", "truss2d"):
        for topology in ("plane3", "plane4"):
            matches = list(args.pytest_dir.rglob(f"boundary-observed-{kind}-{topology}.json"))
            if len(matches) != 1:
                raise RuntimeError(f"Expected one actual observation for {kind}/{topology}")
            observed = json.loads(matches[0].read_text(encoding="utf-8"))
            if (
                observed["quality"] != "passed"
                or observed["measurements"]["exit_code"] != 0
                or not observed["original_revision_unchanged"]
                or not observed["foreign_tenant_rejected"]
            ):
                raise RuntimeError("Actual Worker observation failed")
            if (
                observed["plan"]["execution"]["mesh"]["implementation_hash"]
                != result.mesh.implementation_hash
            ):
                raise RuntimeError(
                    "Worker observation belongs to a different mesher implementation"
                )
            shutil.copyfile(matches[0], HERE / matches[0].name)
            observations.append(matches[0].name)
    record = dict(
        stage="M21-boundary",
        status="READY_FOR_REVIEW",
        date="2026-10-27",
        sources=count,
        source_tree_hash=source_hash,
        installed_tree_hash=installed[1],
        ordinary=dict(
            tests=len(tests),
            failures=0,
            errors=0,
            skipped=0,
            boundary_tests=len(boundary),
            duration_seconds=sum(float(s.get("time", "0")) for s in suites.iter("testsuite")),
            receipt_hash=digest(ordinary.read_bytes()),
        ),
        postgres=dict(
            run=args.pg_run_dir.name,
            totals=totals,
            receipt_hash=digest((args.pg_run_dir / "result.json").read_bytes()),
        ),
        observations=observations,
        mesh_hash=result.mesh.mesh_hash,
        mesher_implementation_hash=result.mesh.implementation_hash,
        lock_hash=digest((ROOT / "uv.lock").read_bytes()),
        test_tree_hash=tree_hash(ROOT / "tests")[1],
        schemas=len(list((ROOT / "contracts").glob("*.schema.json"))),
        openapi_hash=digest((ROOT / "contracts/openapi.json").read_bytes()),
        frontend_contract_hash=digest(
            (ROOT.parent / "frontend/src/lib/backend/contracts.ts").read_bytes()
        ),
        client_tests=client_tests,
        installed_smoke=smoke,
        pynite_engine_hash=digest(
            (ROOT / "src/fea_backend/solvers/pynite_adapter/engine.py").read_bytes()
        ),
        test_hashes={
            str(p.relative_to(ROOT)): digest(p.read_bytes())
            for p in (
                ROOT / "tests/numerical/meshing/test_boundary.py",
                ROOT / "tests/integration/db/test_mesh_plans.py",
            )
        },
        failed_first_pg_run="run-211388b24d1b4730a421722f5ccbc5b4",
        failed_first_pg_reason=(
            "Test requested envelope page 1000; existing maximum is 500; "
            "four Workers had solved successfully"
        ),
        limitations=[
            "Actual Linux isolation not tested",
            "Full database/browser/TCP suite not rerun",
            "Historical Windows native crash root cause unconfirmed",
            "M24 own 3D deferred",
        ],
    )
    (HERE / "acceptance.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            dict(sources=count, ordinary=len(tests), boundary=len(boundary), postgres=totals)
        )
    )


if __name__ == "__main__":
    main()
