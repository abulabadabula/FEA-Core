"""Real independent analytical startup gate. No vendor installation is required."""

import json
import math
from pathlib import Path
from typing import Any
from uuid import UUID

import numpy as np

from fea_backend.domain.compilation import CompileRequest, CompileSettings
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import VerificationReceipt
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.base import SolverAdapter
from fea_backend.solvers.native.frame3d.adapter import Native3DAdapter
from fea_backend.solvers.native.frame3d.kernel import solve
from fea_backend.solvers.registry import capabilities_hash

SUITE_VERSION = "native-spatial-analytical/1"


def benchmark_model() -> dict[str, Any]:
    return dict(
        dimension=3,
        coordinate_system=dict(plane="XYZ", up_axis="Z"),
        nodes=[dict(id="node:i", coordinates=[0, 0, 0]), dict(id="node:j", coordinates=[3, 0, 0])],
        materials=[dict(id="mat:1", E=200e9, nu=0.3, mass_density=7850)],
        sections=[
            dict(id="sec:1", kind="frame3d", material_id="mat:1", A=0.01, Iy=4e-6, Iz=8e-6, J=1e-5)
        ],
        elements=[
            dict(id="member:1", kind="frame3d", node_ids=["node:i", "node:j"], section_id="sec:1")
        ],
        supports=[dict(node_id="node:i", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"])],
        load_patterns=[dict(id="pattern:1", name="benchmark", self_weight_multiplier=0)],
        loads=[
            dict(
                id="load:1",
                kind="nodal",
                pattern_id="pattern:1",
                target_id="node:j",
                force=[0, -1000, 0],
                moment=[0, 0, 0],
            )
        ],
        load_cases=[
            dict(
                id="case:1", kind="linear_static", patterns=[dict(pattern_id="pattern:1", factor=1)]
            )
        ],
    )


def compiled(document: dict[str, Any], settings: CompileSettings | None = None) -> AnalysisModel:
    canonical = CanonicalModel.model_validate(document)
    output = compile_model(
        canonical,
        CompileRequest(
            revision_id=UUID(int=24),
            revision_hash=content_hash(canonical),
            settings=settings or CompileSettings(),
        ),
    )
    if output.model is None:
        raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Native spatial benchmark rejected")
    return output.model


def verification_report(adapter: Native3DAdapter) -> dict[str, Any]:
    adapter.initialize()
    observations = []

    def check(name: str, actual: float, expected: float, absolute: float = 1e-12) -> None:
        if not math.isfinite(actual) or not math.isclose(
            actual, expected, rel_tol=2e-10, abs_tol=absolute
        ):
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "Native spatial analytical check failed"
            )
        observations.append(
            dict(
                name=name,
                observed=actual,
                expected=expected,
                absolute_error=abs(actual - expected),
                relative_tolerance=2e-10,
                absolute_tolerance=absolute,
            )
        )

    E, G, L, A, Iy, Iz, J = 200e9, 200e9 / 2.6, 3.0, 0.01, 4e-6, 8e-6, 1e-5
    for direction in range(6):
        value = benchmark_model()
        load = np.zeros(6)
        load[direction] = 1000
        value["loads"][0].update(force=load[:3].tolist(), moment=load[3:].tolist())
        model = compiled(value)
        if adapter.validate(model, ()):
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "Native spatial adapter rejected benchmark"
            )
        result = solve(model)
        expected = [
            1000 * L / (E * A),
            1000 * L**3 / (3 * E * Iz),
            1000 * L**3 / (3 * E * Iy),
            1000 * L / (G * J),
            1000 * L / (E * Iy),
            1000 * L / (E * Iz),
        ][direction]
        check(f"tip_action_{direction}", result.cases[0].displacements[6 + direction], expected)
        check(f"root_action_{direction}", result.cases[0].reactions[direction], -1000, 1e-7)
    for direction, inertia in ((1, Iz), (2, Iy)):
        value = benchmark_model()
        q = [0, 0, 0]
        q[direction] = -500
        value["loads"] = [
            dict(
                id="udl:1",
                kind="uniform_frame",
                pattern_id="pattern:1",
                target_id="member:1",
                coordinate_system="local",
                value=q,
            )
        ]
        result = solve(compiled(value), stations=3)
        check(
            f"udl_tip_{direction}",
            result.cases[0].displacements[6 + direction],
            -500 * L**4 / (8 * E * inertia),
        )
        check(
            f"udl_mid_{direction}",
            result.submembers[0].cases[0].samples[1].local_translation[direction],
            -500 * (L / 2) ** 2 * (6 * L * L - 4 * L * (L / 2) + (L / 2) ** 2) / (24 * E * inertia),
        )
    value = benchmark_model()
    value["gravity"] = [0, 0, -10]
    value["load_patterns"][0]["self_weight_multiplier"] = 1
    value["loads"] = []
    result = solve(compiled(value))
    check("self_weight", result.cases[0].displacements[8], -7850 * A * 10 * L**4 / (8 * E * Iy))
    # Tip rotation releases are internal coordinates, not the fixed joint values.
    for released, direction, inertia in (("RZ", 1, Iz), ("RY", 2, Iy)):
        value = benchmark_model()
        value["elements"][0]["releases_i"] = [released]
        value["supports"].append(
            dict(node_id="node:j", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"])
        )
        value["loads"] = []
        model = compiled(
            value,
            CompileSettings.model_validate(
                dict(
                    prescribed_displacements=[
                        dict(node_id="node:i", dof="UY" if direction == 1 else "UZ", value=0.002)
                    ]
                )
            ),
        )
        result = solve(model)
        check(
            f"release_settlement_{direction}",
            result.cases[0].reactions[direction],
            3 * E * inertia * 0.002 / L**3,
            1e-7,
        )
        check(
            f"released_moment_{direction}",
            result.submembers[0].cases[0].end_actions[5 if direction == 1 else 4],
            0,
            1e-7,
        )
    value = benchmark_model()
    value["nodes"].append(dict(id="node:m", coordinates=[1.5, 0, 0]))
    value["elements"].append(
        dict(id="member:stub", kind="frame3d", node_ids=["node:m", "node:j"], section_id="sec:1")
    )
    # Startup verifies a two-member chain; implicit splitting has separate tests.
    value["elements"][0]["node_ids"] = ["node:i", "node:m"]
    model = compiled(value)
    result = solve(model)
    index = next(e.index for e in model.dof_map.entries if e.node_id == "node:j" and e.dof == "UY")
    check("two_member_chain", result.cases[0].displacements[index], -1000 * L**3 / (3 * E * Iz))
    root = Path(__file__).resolve().parent
    paths = [
        root / name
        for name in ("elements.py", "kernel.py", "adapter.py", "version.py", "verification.py")
    ]
    paths += [root.parent / name for name in ("elements.py", "kernel.py")]
    paths += [root.parents[2] / "domain" / "spatial_results.py"]
    return dict(
        suite_version=SUITE_VERSION,
        capabilities_hash=capabilities_hash(adapter.capabilities()),
        source_hashes={str(p.relative_to(root.parents[2])): digest(p.read_bytes()) for p in paths},
        observations=observations,
        result_stage="raw",
        quality_certified=False,
    )


def verify(adapter: SolverAdapter) -> VerificationReceipt:
    if type(adapter) is not Native3DAdapter:
        raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Wrong native spatial implementation")
    report = verification_report(adapter)
    # Exercise the ACTUAL adapter and shared normalizer before advertising it. This
    # local provisional registry uses the already completed numerical receipt; it
    # never recurses into verify(), persists a plan or publishes a result.
    from fea_backend.application.analysis_plans.planner import Planner
    from fea_backend.domain.contracts import PlanInput, ResultManifest
    from fea_backend.domain.planning import ResourceLimits
    from fea_backend.postprocessing.version import implementation_hash
    from fea_backend.solvers.registry import Registration, SolverRegistry

    provisional = VerificationReceipt(
        capabilities_hash=capabilities_hash(adapter.capabilities()),
        rule_ids=tuple(r.rule_id for r in adapter.capabilities().verified_rules),
        suite_version=SUITE_VERSION,
        evidence_hash=digest(json.dumps(report, sort_keys=True).encode()),
    )
    caps = adapter.capabilities()
    registry = SolverRegistry(
        (
            Registration(
                engine=caps.engine,
                engine_version=caps.engine_version,
                adapter_version=caps.adapter_version,
                postprocessor_version=None,
                factory=lambda: adapter,
                verify=lambda _: provisional,
                distribution="fea-backend",
            ),
        ),
        allowed_engines=(caps.engine,),
    )
    value = CanonicalModel.model_validate(benchmark_model())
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
                ],
                wall_time_seconds=60,
                memory_mib=512,
            ),
            solver=dict(mode="auto", allowed_engines=[caps.engine]),
            settings=dict(postprocessing={}),
        )
    )
    preview = Planner(registry).preview(
        value, UUID(int=24), content_hash(value), request, ResourceLimits()
    )
    if preview.plan is None:
        raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Native spatial adapter plan rejected")
    plan = preview.plan
    assert plan.execution is not None
    model = compiled(benchmark_model(), plan.execution.settings.compiler)
    raw = adapter.solve(adapter.prepare(model, plan), UUID(int=241))
    manifest = ResultManifest(
        result_id=UUID(int=242),
        revision_id=model.revision_id,
        plan_id=plan.plan_id,
        attempt_id=raw.attempt_id,
        engine=caps.engine,
        engine_version=caps.engine_version,
        adapter_version=caps.adapter_version,
        artifacts=(),
    )
    bundle = adapter.normalize_results(raw, manifest, model=model, plan=plan)
    tip = next(
        (r for r in bundle.fields if r.field == "nodal_translation" and r.entity_id == "node:j"),
        None,
    )
    if (
        bundle.quality != "passed"
        or tip is None
        or tip.components[1] is None
        or not math.isclose(tip.components[1], -0.005625, rel_tol=2e-10, abs_tol=1e-12)
    ):
        raise BackendError(
            "CAPABILITY_VERIFICATION_FAILED", "Native spatial adapter roundtrip failed"
        )
    report["adapter_roundtrip"] = dict(
        quality=bundle.quality, tip_uy=tip.components[1], postprocessor_hash=implementation_hash()
    )
    return VerificationReceipt(
        capabilities_hash=capabilities_hash(adapter.capabilities()),
        rule_ids=tuple(r.rule_id for r in adapter.capabilities().verified_rules),
        suite_version=SUITE_VERSION,
        evidence_hash=digest(
            json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ),
    )
