"""Reproduce source reports and hand-reference solves using an installed wheel."""

import argparse
import ast
import hashlib
import inspect
import json
import shutil
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

from connection_references import benchmarks, mechanism, spatial, unsupported_surface

import fea_backend
from fea_backend.domain.connections import ConnectionCheckResult
from fea_backend.domain.contracts import ResultBundle

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "examples/connections"
REVISION = "00000000-0000-0000-0000-0000000008fd"


def write(name, value):
    path = OUT / name
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def cli(*args, expected=0):
    done = subprocess.run(
        [sys.executable, "-I", "-m", "fea_backend.cli", *map(str, args)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    assert done.returncode == expected, (args, done.returncode, done.stdout[:1000], done.stderr)
    return json.loads(done.stdout)


def plan_input(engine):
    return dict(
        analysis=dict(
            kind="linear_static",
            case_ids=["c"],
            output_fields=[
                "nodal_translation",
                "nodal_rotation",
                "support_force",
                "support_moment",
                "member_force",
                "member_displacement",
            ]
            + (["plane_stress"] if engine == "native-plane-2d" else []),
            wall_time_seconds=60,
            memory_mib=256,
        ),
        solver=dict(allowed_engines=[engine]),
        settings=dict(postprocessing={}),
    )


def vendor_inventory():
    from Pynite import FEModel3D

    path = Path(inspect.getfile(FEModel3D))
    tree = ast.parse(path.read_text(encoding="utf-8"))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "FEModel3D")
    methods = sorted(n.name for n in cls.body if isinstance(n, ast.FunctionDef))
    selected = (
        "add_node",
        "add_member",
        "def_support",
        "def_node_disp",
        "def_releases",
        "add_plate",
        "add_quad",
    )
    return dict(
        distribution="PyniteFEA",
        version=version("PyniteFEA"),
        source_file="Pynite/FEModel3D.py",
        source_hash="sha256:" + hashlib.sha256(path.read_bytes()).hexdigest(),
        selected_signatures={
            name: str(inspect.signature(getattr(FEModel3D, name))) for name in selected
        },
        dedicated_mpc_name_matches=[
            name
            for name in methods
            if any(
                word in name.lower()
                for word in ("mpc", "diaphragm", "rigid", "equal", "constraint")
            )
        ],
        assessment=(
            "Local pinned source inventory only; "
            "method names do not establish mathematical capability."
        ),
        current_platform_spatial_mpc_enabled=False,
        current_platform_shell_solid_enabled=False,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-directory", type=Path)
    args = parser.parse_args()
    assert not Path(fea_backend.__file__).resolve().is_relative_to(ROOT / "src")
    OUT.mkdir(parents=True, exist_ok=True)
    write("catalog.json", cli("connection-capabilities"))
    inventory = vendor_inventory()
    assert inventory["version"] == "3.2.0"
    write("pynite-source-inventory.json", inventory)
    observations = []
    for name, model, engine, expected, members in benchmarks():
        source = write(name + ".model.json", model)
        request = write(name + ".connection-request.json", dict(model=model, revision_id=REVISION))
        report = ConnectionCheckResult.model_validate(cli("connection-check", request))
        assert report.complete and not report.analysis_ready and not report.stability_checked
        write(name + ".connection-report.json", report.model_dump(mode="json"))
        requested = write(name + ".plan-input.json", plan_input(engine))
        result = cli(
            "solve-model",
            source,
            "--request",
            requested,
            "--engine",
            engine,
            "--normalize",
            "--revision-id",
            REVISION,
        )
        bundle = ResultBundle.model_validate(result)
        assert bundle.quality == "passed"
        rows = []
        for node, dof, value in expected:
            field = "nodal_rotation" if dof == "RZ" else "nodal_translation"
            row = next(r for r in bundle.fields if r.entity_id == node and r.field == field)
            actual = row.components[2 if dof == "RZ" else 0 if dof == "UX" else 1]
            assert actual is not None and abs(actual - value) <= 1e-10 * max(abs(value), 1e-2)
            rows.append(dict(node=node, dof=dof, expected=value, observed=actual))
        for member, value in members:
            found = [
                r for r in bundle.fields if r.entity_id == member and r.field == "member_force"
            ]
            assert found and all(
                r.components[0] is not None and abs(r.components[0] - value) <= 1e-8 for r in found
            )
        if "plane-axial" in name:
            stresses = [r for r in bundle.fields if r.field == "plane_stress"]
            assert stresses and all(
                r.components[0] is not None and abs(r.components[0] - 150) < 1e-8 for r in stresses
            )
        write(name + ".bundle.json", result)
        observations.append(
            dict(name=name, engine=engine, quality=bundle.quality, displacements=rows)
        )
    boundaries = []
    for name, model, engine, report_exit in (
        ("released-mechanism", mechanism(), "native-2d", 0),
        ("shell-unverified", unsupported_surface(), "pynite-3d", 2),
    ):
        request = write(name + ".connection-request.json", dict(model=model))
        report = cli("connection-check", request, expected=report_exit)
        assert not report["stability_checked"] and not report["analysis_ready"]
        write(name + ".connection-report.json", report)
        source = write(name + ".model.json", model)
        requested = write(name + ".plan-input.json", plan_input(engine))
        rejected = cli(
            "solve-model",
            source,
            "--request",
            requested,
            "--engine",
            engine,
            "--normalize",
            "--revision-id",
            REVISION,
            expected=2,
        )
        assert rejected["code"] in {
            "NUMERICAL_INSTABILITY",
            "NUMERICAL_ILL_CONDITIONED",
            "SOLVER_CAPABILITY_UNSUPPORTED",
            "PLAN_MODEL_INVALID",
        }
        write(name + ".rejection.json", rejected)
        boundaries.append(dict(name=name, code=rejected["code"]))
    for kind in ("Equal", "Diaphragm", "Body"):
        model = spatial()
        constraint = dict(id="mpc", kind=kind, node_ids=["a", "b"], dofs=["UX", "UY"])
        if kind == "Body":
            constraint.update(
                dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"], body=dict(reference_node_id="a")
            )
        if kind == "Diaphragm":
            constraint["diaphragm"] = dict(reference_node_id="a", plane="XY")
        model["constraints"] = [constraint]
        source = write("spatial-" + kind.lower() + ".model.json", model)
        requested = write("spatial-" + kind.lower() + ".plan-input.json", plan_input("pynite-3d"))
        rejected = cli(
            "solve-model",
            source,
            "--request",
            requested,
            "--engine",
            "pynite-3d",
            "--normalize",
            "--revision-id",
            REVISION,
            expected=2,
        )
        assert rejected["code"] in {"PLAN_MODEL_INVALID", "SOLVER_CAPABILITY_UNSUPPORTED"}
        write("spatial-" + kind.lower() + ".rejection.json", rejected)
        boundaries.append(dict(name="spatial-" + kind.lower(), code=rejected["code"]))
    if args.capture_directory:
        captures = sorted(args.capture_directory.rglob("connections-*.api.json"))
        assert len(captures) == 4, captures
        for capture in captures:
            shutil.copyfile(capture, OUT / capture.name)
    files = {
        p.name: "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(OUT.iterdir())
        if p.is_file() and p.name not in {"replay.json", "acceptance.json"}
    }
    write(
        "replay.json",
        dict(
            installed_cli=True,
            worker_publication_claimed=False,
            hand_reference_solves=observations,
            closed_boundaries=boundaries,
            files=files,
        ),
    )
    print(
        json.dumps(
            dict(
                installed_cli_solves=len(observations),
                closed_boundaries=len(boundaries),
                files=len(files),
            )
        )
    )


if __name__ == "__main__":
    main()
