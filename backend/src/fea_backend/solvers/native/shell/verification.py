"""Independent MITC4/beam analytical calibration and actual adapter quality gate."""

import json
import math
from pathlib import Path
from typing import Any
from uuid import UUID

from fea_backend.domain.compilation import CompileRequest, CompileSettings
from fea_backend.domain.contracts import AnalysisModel, PlanInput, ResultManifest
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits, VerificationReceipt
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.base import SolverAdapter
from fea_backend.solvers.native.shell.adapter import ADAPTER_VERSION, ENGINE, NativeShellAdapter
from fea_backend.solvers.native.shell.kernel import solve
from fea_backend.solvers.registry import Registration, SolverRegistry, capabilities_hash

SUITE_VERSION = "native-planar-surfaces-analytical/3"
POLICY = CompileSettings(shell_policy="mitc4_rectangular_cartesian")
SURFACE_POLICY = CompileSettings(shell_policy="rectangular_surface_cartesian")
PLANAR_POLICY = CompileSettings(shell_policy="planar_surface_cartesian")


def planar_benchmark(kind: str, *, mixed: bool = False) -> dict[str, Any]:
    behavior = "Shell-Thick" if kind == "quad-shell" else "Membrane"
    value = surface_benchmark(behavior, mixed=mixed)
    if kind == "triangle-membrane":
        source = value["elements"][0]
        value["elements"][0:1] = [
            {**source, "id": "tri0", "node_ids": ["n0", "n1", "n2"]},
            {**source, "id": "tri1", "node_ids": ["n0", "n2", "n3"]},
        ]
    else:
        value["nodes"][2]["coordinates"][1] = 1.3
        loads: list[dict[str, Any]] = [
            dict(
                id=f"boundary{i}",
                kind="nodal",
                pattern_id="pattern",
                target_id=f"n{i}",
                force=[0.0, 0.0, 0.0],
                moment=[0.0, 0.0, 0.0],
            )
            for i in range(4)
        ]
        # Continuum boundary tractions for constant Nxx=1 or Mxx=D*0.001.
        magnitude = 1.0 if behavior == "Membrane" else 1e7 * 0.1**3 / 12 * 0.001
        for i, node in enumerate(value["nodes"]):
            j = (i + 1) % 4
            dy = value["nodes"][j]["coordinates"][1] - node["coordinates"][1]
            for end in (i, j):
                loads[end]["force" if behavior == "Membrane" else "moment"][
                    0 if behavior == "Membrane" else 1
                ] += magnitude * dy / 2
        value["loads"] = loads
        if mixed and kind == "quad-shell":
            # Constant couples from the exact cylindrical beam curvature/twist.
            for frame in value["elements"][1:]:
                i, j = (int(n[1:]) for n in frame["node_ids"])
                dx = value["nodes"][j]["coordinates"][0] - value["nodes"][i]["coordinates"][0]
                dy = value["nodes"][j]["coordinates"][1] - value["nodes"][i]["coordinates"][1]
                L = math.hypot(dx, dy)
                tx, ty = dx / L, dy / L
                torsion, bending = 50 * 0.001 * tx * ty, 100 * 0.001 * tx * tx
                couple = (torsion * tx - bending * ty, torsion * ty + bending * tx, 0.0)
                for node, sign in ((i, -1), (j, 1)):
                    for axis in range(3):
                        loads[node]["moment"][axis] += sign * couple[axis]
    return value


def surface_benchmark(behavior: str, *, mixed: bool = False) -> dict[str, Any]:
    value = benchmark_model(mixed=mixed)
    value["sections"][0]["behavior"] = behavior
    value["elements"][0]["formulation"] = behavior
    if behavior == "Membrane":
        for load in value["loads"]:
            load["force"], load["moment"] = [0.5, 0, 0], [0, 0, 0]
    return value


def surface_outputs(behavior: str) -> tuple[str, ...]:
    fields: tuple[str, ...] = (
        "nodal_translation",
        "nodal_rotation",
        "support_force",
        "support_moment",
        "member_force",
        "member_displacement",
        "shell_surface_stress",
    )
    if behavior != "Plate-Thin":
        fields += ("shell_membrane_force",)
    if behavior != "Membrane":
        fields += ("shell_bending_moment", "shell_shear_force")
    return fields


def benchmark_model(*, mixed: bool = False) -> dict[str, Any]:
    value: dict[str, Any] = dict(
        dimension=3,
        coordinate_system=dict(plane="XYZ", up_axis="Z"),
        nodes=[
            dict(id=f"n{i}", coordinates=list(p))
            for i, p in enumerate(((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)))
        ],
        materials=[dict(id="mat", E=1e7, nu=0.0, mass_density=100)],
        sections=[
            dict(
                id="section",
                kind="surface",
                material_id="mat",
                thickness=0.1,
                behavior="Shell-Thick",
            )
        ],
        elements=[
            dict(
                id="shell",
                kind="surface",
                formulation="Shell-Thick",
                node_ids=["n0", "n1", "n2", "n3"],
                section_id="section",
            )
        ],
        supports=[
            dict(node_id=n, fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"]) for n in ("n0", "n3")
        ],
        load_patterns=[dict(id="pattern", name="moment", self_weight_multiplier=0)],
        loads=[
            dict(
                id=f"load{i}",
                kind="nodal",
                pattern_id="pattern",
                target_id=f"n{i}",
                force=[0, 0, 0],
                moment=[0, 0.5, 0],
            )
            for i in (1, 2)
        ],
        load_cases=[
            dict(id="case", kind="linear_static", patterns=[dict(pattern_id="pattern", factor=1)])
        ],
    )
    if mixed:
        value["sections"].append(
            dict(
                id="beam-section",
                kind="frame3d",
                material_id="mat",
                A=0.01,
                Iy=1e-5,
                Iz=2e-5,
                J=1e-5,
            )
        )
        for i, (a, b) in enumerate((("n0", "n1"), ("n3", "n2"))):
            value["elements"].append(
                dict(id=f"beam{i}", kind="frame3d", node_ids=[a, b], section_id="beam-section")
            )
    return value


def compiled(value: dict[str, Any], settings: CompileSettings = POLICY) -> AnalysisModel:
    model = CanonicalModel.model_validate(value)
    result = compile_model(
        model,
        CompileRequest(
            revision_id=UUID(int=23), revision_hash=content_hash(model), settings=settings
        ),
    )
    if result.model is None:
        raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Shell benchmark compilation rejected")
    return result.model


def verification_report(adapter: NativeShellAdapter) -> dict[str, Any]:
    adapter.initialize()
    observations = []

    def check(name: str, actual: float, expected: float, absolute: float = 1e-12) -> None:
        if not math.isfinite(actual) or not math.isclose(
            actual, expected, rel_tol=2e-10, abs_tol=absolute
        ):
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "MITC4 analytical calibration failed"
            )
        observations.append(
            dict(
                name=name, observed=actual, expected=expected, absolute_error=abs(actual - expected)
            )
        )

    for mixed in (False, True):
        model = compiled(benchmark_model(mixed=mixed))
        result = solve(model)
        EI = 1e7 * 0.1**3 / 12 + (200 if mixed else 0)
        for node in ("n1", "n2"):
            for dof, expected in (("UZ", -1 / (2 * EI)), ("RY", 1 / EI)):
                index = next(
                    e.index for e in model.dof_map.entries if e.node_id == node and e.dof == dof
                )
                check(
                    f"{'mixed' if mixed else 'shell'}_{node}_{dof}",
                    result.cases[0].displacements[index],
                    expected,
                )
    value = benchmark_model()
    value["loads"] = [
        dict(
            id=f"force{i}",
            kind="nodal",
            pattern_id="pattern",
            target_id=f"n{i}",
            force=[0.5, 0, 0],
            moment=[0, 0, 0],
        )
        for i in (1, 2)
    ]
    model = compiled(value)
    result = solve(model)
    for node in ("n1", "n2"):
        index = next(e.index for e in model.dof_map.entries if e.node_id == node and e.dof == "UX")
        check("membrane_" + node, result.cases[0].displacements[index], 1e-6)
    value = benchmark_model()
    value["loads"] = []
    value["gravity"] = [0, 0, -10]
    value["load_patterns"][0]["self_weight_multiplier"] = 1
    model = compiled(value)
    result = solve(model)
    reaction = sum(
        result.cases[0].reactions[e.index] for e in model.dof_map.entries if e.dof == "UZ"
    )
    check("selfweight_force", reaction, 100, 1e-7)
    for behavior in ("Membrane", "Plate-Thin", "Shell-Thin"):
        for mixed in (False, True):
            model = compiled(surface_benchmark(behavior, mixed=mixed), SURFACE_POLICY)
            result = solve(model)
            if behavior == "Membrane":
                dof, expected = "UX", 1 / (1e6 + (2e5 if mixed else 0))
            else:
                dof, expected = "UZ", -1 / (2 * (1e7 * 0.1**3 / 12 + (200 if mixed else 0)))
            for node in ("n1", "n2"):
                index = next(
                    e.index for e in model.dof_map.entries if e.node_id == node and e.dof == dof
                )
                check(
                    f"{behavior}_{mixed}_{node}_{dof}",
                    result.cases[0].displacements[index],
                    expected,
                )
    for kind, mixed in (
        ("triangle-membrane", False),
        ("triangle-membrane", True),
        ("quad-membrane", False),
        ("quad-shell", False),
        ("quad-shell", True),
    ):
        model = compiled(planar_benchmark(kind, mixed=mixed), PLANAR_POLICY)
        result = solve(model)
        dof = "UZ" if kind == "quad-shell" else "UX"
        expected = -0.0005 if kind == "quad-shell" else 1 / (1e6 + (2e5 if mixed else 0))
        index = next(e.index for e in model.dof_map.entries if e.node_id == "n1" and e.dof == dof)
        check(f"{kind}_{mixed}_{dof}", result.cases[0].displacements[index], expected)
    source = Path(__file__).resolve().parents[3]
    files = [
        *Path(__file__).resolve().parent.glob("*.py"),
        source / "preprocessing/shell_geometry.py",
        source / "preprocessing/planar_geometry.py",
        source / "preprocessing/compiler.py",
        source / "preprocessing/validation.py",
        source / "domain/shell_results.py",
        source / "postprocessing/shell.py",
        source / "postprocessing/shell_bundle.py",
    ]
    return dict(
        suite_version=SUITE_VERSION,
        observations=observations,
        capabilities_hash=capabilities_hash(adapter.capabilities()),
        source_hashes={
            p.relative_to(source).as_posix(): digest(p.read_bytes()) for p in sorted(files)
        },
    )


def verify(adapter: SolverAdapter) -> VerificationReceipt:
    if type(adapter) is not NativeShellAdapter:
        raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Wrong native MITC4 adapter")
    from fea_backend.application.analysis_plans.planner import Planner
    from fea_backend.postprocessing.version import implementation_hash

    report = verification_report(adapter)
    caps = adapter.capabilities()
    receipt = VerificationReceipt(
        capabilities_hash=capabilities_hash(caps),
        rule_ids=tuple(r.rule_id for r in caps.verified_rules),
        suite_version=SUITE_VERSION,
        evidence_hash=digest(json.dumps(report, sort_keys=True).encode()),
    )
    registry = SolverRegistry(
        (
            Registration(
                engine=ENGINE,
                engine_version=caps.engine_version,
                adapter_version=ADAPTER_VERSION,
                postprocessor_version=None,
                factory=lambda: adapter,
                verify=lambda _: receipt,
                distribution="fea-backend",
            ),
        ),
        allowed_engines=(ENGINE,),
    )
    documents = [
        (
            surface_benchmark(behavior, mixed=mixed),
            POLICY if behavior == "Shell-Thick" else SURFACE_POLICY,
            behavior,
        )
        for behavior, mixed in (
            (b, m)
            for b in ("Shell-Thick", "Membrane", "Plate-Thin", "Shell-Thin")
            for m in (False, True)
        )
    ]
    documents += [
        (
            planar_benchmark(kind, mixed=mixed),
            PLANAR_POLICY,
            "Shell-Thick" if kind == "quad-shell" else "Membrane",
        )
        for kind, mixed in (
            ("triangle-membrane", False),
            ("triangle-membrane", True),
            ("quad-membrane", False),
            ("quad-shell", False),
            ("quad-shell", True),
        )
    ]
    for document, policy, behavior in documents:
        value = CanonicalModel.model_validate(document)
        request = PlanInput.model_validate(
            dict(
                analysis=dict(
                    kind="linear_static",
                    case_ids=["case"],
                    output_fields=surface_outputs(behavior),
                    wall_time_seconds=60,
                    memory_mib=512,
                ),
                solver=dict(mode="auto", allowed_engines=[ENGINE]),
                settings=dict(compiler=policy.model_dump(mode="json"), postprocessing={}),
            )
        )
        preview = Planner(registry).preview(
            value, UUID(int=23), content_hash(value), request, ResourceLimits()
        )
        if preview.plan is None:
            raise BackendError("CAPABILITY_VERIFICATION_FAILED", "MITC4 roundtrip plan rejected")
        plan = preview.plan
        assert plan.execution is not None
        model = compiled(document, plan.execution.settings.compiler)
        raw = adapter.solve(adapter.prepare(model, plan), UUID(int=231))
        manifest = ResultManifest(
            result_id=UUID(int=232),
            revision_id=model.revision_id,
            plan_id=plan.plan_id,
            attempt_id=raw.attempt_id,
            engine=ENGINE,
            engine_version=caps.engine_version,
            adapter_version=ADAPTER_VERSION,
            artifacts=(),
        )
        bundle = adapter.normalize_results(raw, manifest, model=model, plan=plan)
        if bundle.quality != "passed":
            raise BackendError("CAPABILITY_VERIFICATION_FAILED", "MITC4 independent quality failed")
    report["actual_adapter_and_independent_quality"] = "passed"
    report["postprocessor_hash"] = implementation_hash()
    return receipt.model_copy(
        update={
            "evidence_hash": digest(
                json.dumps(report, sort_keys=True, separators=(",", ":")).encode()
            )
        }
    )
