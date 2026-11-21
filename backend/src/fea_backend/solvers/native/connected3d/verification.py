"""Analytical calibration and actual frozen-plan round trips for spatial connections."""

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
from fea_backend.solvers.native.connected3d.adapter import NativeConnected3DAdapter
from fea_backend.solvers.native.connected3d.version import ADAPTER_VERSION, ENGINE
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from fea_backend.solvers.native.shell.kernel import solve
from fea_backend.solvers.registry import Registration, SolverRegistry, capabilities_hash

SUITE_VERSION = "native-spatial-building-static-analytical/3"
POLICY = CompileSettings(
    constraint_policy="spatial_rigid_3d", shell_policy="planar_surface_cartesian"
)
OUTPUTS = (
    "nodal_translation",
    "nodal_rotation",
    "support_force",
    "support_moment",
    "constraint_force",
    "constraint_moment",
    "member_force",
    "member_displacement",
)


def rigid_benchmark(*, distributed: bool = False) -> dict[str, Any]:
    v = benchmark_model()
    v["elements"][0]["end_geometry"] = dict(rigid_length_i=0.4, rigid_length_j=0.3)
    if distributed:
        v["loads"] = [
            dict(
                id="load:1",
                kind="uniform_frame",
                pattern_id="pattern:1",
                target_id="member:1",
                coordinate_system="global",
                value=[0, -1000, 0],
            )
        ]
    return v


def floor_benchmark() -> dict[str, Any]:
    v = benchmark_model()
    v["nodes"] = [
        dict(id=f"{side}{i}", coordinates=[x, 0, z])
        for i, x in enumerate((-2, 0, 2))
        for side, z in (("b", 0), ("t", 3))
    ]
    v["elements"] = [
        dict(id=f"col{i}", kind="frame3d", node_ids=[f"b{i}", f"t{i}"], section_id="sec:1")
        for i in range(3)
    ]
    v["supports"] = [
        dict(node_id=f"b{i}", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"]) for i in range(3)
    ]
    v["constraints"] = [
        dict(
            id="floor",
            kind="Diaphragm",
            node_ids=["t0", "t1", "t2"],
            dofs=["UX", "UY"],
            diaphragm=dict(reference_node_id="t1"),
        )
    ]
    v["loads"][0].update(target_id="t1", force=[1000, 0, 0], moment=[0, 0, 0])
    return v


def wall_benchmark() -> dict[str, Any]:
    v = benchmark_model()
    v["nodes"] = [
        dict(id=n, coordinates=p)
        for n, p in (
            ("w0", [0, 0, 0]),
            ("w1", [2, 0, 0]),
            ("w2", [2, 0, 3]),
            ("w3", [0, 0, 3]),
            ("master", [1, 0, 3]),
            ("tip", [4, 0, 3]),
        )
    ]
    v["sections"].append(
        dict(
            id="wallsec", kind="surface", material_id="mat:1", thickness=0.2, behavior="Shell-Thick"
        )
    )
    v["elements"] = [
        dict(
            id="wall",
            kind="surface",
            node_ids=["w0", "w1", "w2", "w3"],
            section_id="wallsec",
            formulation="Shell-Thick",
        ),
        dict(
            id="beam",
            kind="frame3d",
            node_ids=["master", "tip"],
            section_id="sec:1",
            end_geometry=dict(rigid_length_i=1.0),
        ),
    ]
    v["supports"] = [
        dict(node_id=n, fixed_dofs=["UX", "UY", "UZ", "RX", "RZ"]) for n in ("w0", "w1")
    ]
    v["constraints"] = [
        dict(
            id="wall-patch",
            kind="Body",
            node_ids=["master", "w2", "w3"],
            dofs=["UX", "UY", "UZ", "RX"],
            body=dict(reference_node_id="master"),
        )
    ]
    v["loads"][0].update(target_id="tip", force=[0, 0, -1000], moment=[0, 0, 0])
    return v


def compiled(document: dict[str, Any], settings: CompileSettings = POLICY) -> AnalysisModel:
    source = CanonicalModel.model_validate(document)
    result = compile_model(
        source,
        CompileRequest(
            revision_id=UUID(int=24), revision_hash=content_hash(source), settings=settings
        ),
    )
    if result.model is None:
        raise BackendError(
            "CAPABILITY_VERIFICATION_FAILED", f"Spatial connection compile rejected: {result}"
        )
    return result.model


def roundtrip(
    adapter: NativeConnected3DAdapter, registry: SolverRegistry, document: dict[str, Any]
) -> Any:
    from fea_backend.application.analysis_plans.planner import Planner

    source = CanonicalModel.model_validate(document)
    fields = OUTPUTS + (
        (
            "shell_membrane_force",
            "shell_bending_moment",
            "shell_shear_force",
            "shell_surface_stress",
        )
        if any(
            e.kind == "surface" and e.formulation in {"Shell-Thick", "Shell-Thin"}
            for e in source.elements
        )
        else ()
    )
    behaviors = {e.formulation for e in source.elements if e.kind == "surface"}
    if source.building is not None:
        from fea_backend.domain.building_results import PIER_FIELDS, STORY_FIELDS

        fields += STORY_FIELDS + (PIER_FIELDS if source.building.piers else ())
    if behaviors == {"Membrane"}:
        fields += ("shell_membrane_force", "shell_surface_stress")
    elif behaviors == {"Plate-Thin"}:
        fields += ("shell_bending_moment", "shell_shear_force", "shell_surface_stress")
    request = PlanInput.model_validate(
        dict(
            analysis=dict(
                kind="linear_static",
                case_ids=["case:1"],
                output_fields=fields,
                wall_time_seconds=60,
                memory_mib=512,
            ),
            solver=dict(mode="auto", allowed_engines=[ENGINE]),
            settings=dict(compiler=POLICY.model_dump(mode="json"), postprocessing={}),
        )
    )
    preview = Planner(registry).preview(
        source, UUID(int=24), content_hash(source), request, ResourceLimits()
    )
    if preview.plan is None:
        raise BackendError("CAPABILITY_VERIFICATION_FAILED", f"Connection plan rejected: {preview}")
    plan = preview.plan
    assert plan.execution is not None
    model = compiled(document, plan.execution.settings.compiler)
    raw = adapter.solve(adapter.prepare(model, plan), UUID(int=241))
    caps = adapter.capabilities()
    manifest = ResultManifest(
        result_id=UUID(int=242),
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
        assert bundle.normalization is not None
        failed = [m for m in bundle.normalization.quality.metrics if m.status != "passed"]
        raise BackendError(
            "CAPABILITY_VERIFICATION_FAILED", f"Independent connection quality failed: {failed}"
        )
    return model, plan, raw, bundle


def verify(adapter: SolverAdapter) -> VerificationReceipt:
    if type(adapter) is not NativeConnected3DAdapter:
        raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Wrong spatial connection adapter")
    adapter.initialize()
    observations = []

    def check(name: str, actual: float, expected: float) -> None:
        if not math.isclose(actual, expected, rel_tol=2e-9, abs_tol=1e-10):
            raise BackendError("CAPABILITY_VERIFICATION_FAILED", f"{name}: {actual} != {expected}")
        observations.append(dict(name=name, actual=actual, expected=expected))

    for distributed in (False, True):
        m = compiled(rigid_benchmark(distributed=distributed))
        r = solve(m)
        tip = next(e.index for e in m.dof_map.entries if e.node_id == "node:j" and e.dof == "UY")
        span, b, EI = 2.3, 0.3, 200e9 * 8e-6
        expected = (
            -1000
            / EI
            * (span**4 / 8 + b * span**3 / 2 + 3 * b * b * span * span / 4 + b**3 * span / 2)
            if distributed
            else -1000 / EI * (span**3 / 3 + b * span * span + b * b * span)
        )
        check(f"rigid_tip_{distributed}", r.cases[0].displacements[tip], expected)
    m = compiled(floor_benchmark())
    r = solve(m)
    for node in ("t0", "t1", "t2"):
        i = next(e.index for e in m.dof_map.entries if e.node_id == node and e.dof == "UX")
        # Vertical member global X bends about section Iy with the native reference axes.
        check("floor_" + node, r.cases[0].displacements[i], 1000 * 3**3 / (9 * 200e9 * 4e-6))
    caps = adapter.capabilities()
    receipt = VerificationReceipt(
        capabilities_hash=capabilities_hash(caps),
        rule_ids=tuple(r.rule_id for r in caps.verified_rules),
        suite_version=SUITE_VERSION,
        evidence_hash=digest(json.dumps(observations, sort_keys=True).encode()),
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
    for doc in (
        rigid_benchmark(),
        rigid_benchmark(distributed=True),
        floor_benchmark(),
        wall_benchmark(),
    ):
        roundtrip(adapter, registry, doc)
    from fea_backend.solvers.native.connected3d.effective_benchmarks import benchmark

    for mode in (
        "point",
        "uniform",
        "modified",
        "rigid-uniform",
        "floor",
        "wall",
        "Membrane",
        "Plate-Thin",
        "Shell-Thin",
        "Shell-Thick",
    ):
        document = benchmark(mode)
        if mode in {"point", "uniform", "modified"}:
            model = compiled(document)
            result = solve(model)
            tip = next(
                e.index for e in model.dof_map.entries if e.node_id == "node:j" and e.dof == "UY"
            )
            bending = 200e9 * 8e-6 * (0.35 if mode == "modified" else 1.0)
            shear = 200e9 / 2.6 * 2e-5 * (0.5 if mode == "modified" else 1.0)
            expected = (
                -1000 * (3.0**4 / (8 * bending) + 3.0**2 / (2 * shear))
                if mode == "uniform"
                else -1000 * (3.0**3 / (3 * bending) + 3.0 / shear)
            )
            check("Timoshenko_" + mode, result.cases[0].displacements[tip], expected)
        roundtrip(adapter, registry, document)
    from fea_backend.solvers.native.connected3d.building_benchmarks import (
        benchmark as building_benchmark,
    )
    from fea_backend.solvers.native.connected3d.building_benchmarks import column_displacement

    for mode in ("columns", "frame-wall", "rigid-gravity"):
        _, _, _, bundle = roundtrip(adapter, registry, building_benchmark(mode))
        for level in range(1, 4):
            rows = {row.field: row for row in bundle.fields if row.entity_id == f"story{level}"}
            if mode == "columns":
                check(
                    f"building_u_{level}",
                    rows["story_translation"].components[0],
                    column_displacement(level),
                )
            if mode != "rigid-gravity":
                check(
                    f"building_V_{mode}_{level}",
                    rows["story_force"].components[0],
                    sum(j * 1000 for j in range(level, 4)),
                )
                check(
                    f"building_M_{mode}_{level}",
                    rows["story_moment"].components[1],
                    sum(j * 1000 * (j - level + 1) * 3 for j in range(level, 4)),
                )
    root = Path(__file__).resolve().parents[3]
    # Pin all runtime sources, including independent reconstruction, for this gate.
    report = dict(
        observations=observations,
        roundtrips=17,
        sources={
            p.relative_to(root).as_posix(): digest(p.read_bytes())
            for p in sorted(root.rglob("*.py"))
        },
    )
    return receipt.model_copy(
        update=dict(evidence_hash=digest(json.dumps(report, sort_keys=True).encode()))
    )
