"""Independent axial/EB references and real adapter normalization before advertising Equal."""

import json
import math
from pathlib import Path
from typing import Any
from uuid import UUID

from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import PlanInput, ResultManifest
from fea_backend.domain.equal_results import EqualSolveRequest
from fea_backend.domain.planning import ResourceLimits, VerificationReceipt
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.errors import BackendError
from fea_backend.postprocessing.equal import check_equal
from fea_backend.postprocessing.version import implementation_hash as post_hash
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.base import SolverAdapter
from fea_backend.solvers.native.equal import implementation_hash, solve_equal
from fea_backend.solvers.native.equal_adapter import ENGINE, OUTPUTS, NativeEqualAdapter
from fea_backend.solvers.registry import Registration, SolverRegistry, capabilities_hash

SUITE_VERSION = "native-equal-analytic-acceptance/1"


def benchmark_model(kind: str = "axial") -> dict[str, Any]:
    frame = kind in {"frame", "hinge", "uniform-local", "uniform-global", "self-weight"}
    model: dict[str, Any] = dict(
        schema_version="fea-model/1.0",
        dimension=2,
        coordinate_system=dict(plane="XY", up_axis="Y"),
        nodes=[
            dict(id=f"{end}{i}", coordinates=[x, i, 0])
            for i in range(2)
            for end, x in (("a", 0), ("b", 1))
        ],
        materials=[dict(id="m", E=1000)],
        sections=[
            dict(
                id=f"s{i}",
                kind="frame2d" if frame else "truss2d",
                material_id="m",
                A=i + 1,
                **(dict(Iz=i + 1) if frame else {}),
            )
            for i in range(2)
        ],
        elements=[
            dict(
                id=f"e{i}",
                kind="frame2d" if frame else "truss2d",
                node_ids=[f"a{i}", f"b{i}"],
                section_id=f"s{i}",
            )
            for i in range(2)
        ],
        supports=[
            entry
            for i in range(2)
            for entry in (
                dict(node_id=f"a{i}", fixed_dofs=["UX", "UY", "RZ"] if frame else ["UX", "UY"]),
                dict(node_id=f"b{i}", fixed_dofs=[] if frame else ["UY"]),
            )
        ],
        constraints=[
            dict(
                id="tie",
                kind="Equal",
                node_ids=["b0", "b1"],
                dofs=["UY", "RZ"] if frame else ["UX"],
            )
        ],
        load_patterns=[dict(id="p", name="Analytical Equal", self_weight_multiplier=0)],
        loads=[
            dict(
                id="f",
                kind="nodal",
                pattern_id="p",
                target_id="b0",
                force=[0, -900, 0] if frame else [300, 0, 0],
                moment=[0, 0, 30 if kind == "hinge" else 0],
            )
        ],
        load_cases=[dict(id="c", kind="linear_static", patterns=[dict(pattern_id="p", factor=1)])],
    )
    if kind == "hinge":
        model["elements"][1]["releases_j"] = ["RZ"]
    if kind == "mixed":
        model["elements"][0]["kind"] = "frame2d"
        model["sections"][0].update(kind="frame2d", Iz=1)
        model["supports"][0]["fixed_dofs"].append("RZ")
        model["supports"][1]["fixed_dofs"].append("RZ")
    if kind.startswith("uniform-"):
        model["loads"].append(
            dict(
                id="udl",
                kind="uniform_frame",
                pattern_id="p",
                target_id="e0",
                coordinate_system=kind.split("-")[1],
                value=[0, -300, 0],
            )
        )
    if kind == "self-weight":
        model["materials"][0]["mass_density"] = 100
        model["gravity"] = [0, -10, 0]
        model["load_patterns"][0]["self_weight_multiplier"] = 1
    return model


def verification_report(adapter: NativeEqualAdapter) -> dict[str, Any]:
    adapter.initialize()
    observations: list[dict[str, object]] = []
    requests = []
    references: dict[tuple[str, str], float] = {}

    def close(name: str, observed: float, expected: float) -> None:
        if not math.isfinite(observed) or not math.isclose(
            observed, expected, rel_tol=3e-11, abs_tol=1e-10
        ):
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "Equal analytical acceptance failed"
            )
        observations.append(dict(name=name, observed=observed, expected=expected))

    for kind in (
        "axial",
        "settlement",
        "prescribed",
        "frame",
        "hinge",
        "mixed",
        "uniform-local",
        "uniform-global",
        "self-weight",
    ):
        source = benchmark_model(kind)
        compiler: dict[str, Any] = dict(constraint_policy="equal_2d")
        if kind == "settlement":
            compiler["prescribed_displacements"] = [dict(node_id="a0", dof="UX", value=0.2)]
            source["load_cases"].append(
                dict(
                    id="reverse", kind="linear_static", patterns=[dict(pattern_id="p", factor=-0.5)]
                )
            )
        if kind == "prescribed":
            source["supports"][1]["fixed_dofs"].append("UX")
            compiler["prescribed_displacements"] = [dict(node_id="b0", dof="UX", value=0.05)]
        request = EqualSolveRequest.model_validate(
            dict(
                model=source, revision_id=str(UUID(int=220)), compiler=compiler, member_stations=11
            )
        )
        raw = solve_equal(request)
        if check_equal(request, raw).quality.status != "passed":
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "Equal independent raw check failed"
            )
        indices = {(d.node_id, d.dof): d.index for d in raw.dof_map.entries}
        beam = kind in {"frame", "hinge", "uniform-local", "uniform-global", "self-weight"}
        for case in raw.cases:
            expected = (
                (
                    -0.095
                    if kind == "hinge"
                    else -0.1125
                    if kind.startswith("uniform-")
                    else -0.225
                    if kind == "self-weight"
                    else -0.1
                )
                if beam
                else (
                    1 / 6
                    if kind == "settlement" and case.case_id == "c"
                    else 1 / 60
                    if kind == "settlement"
                    else 0.05
                    if kind == "prescribed"
                    else 0.1
                )
            )
            close(
                kind + "/" + case.case_id,
                case.displacements[indices["b0", "UY" if beam else "UX"]],
                expected,
            )
            references[kind, case.case_id] = expected
        if kind == "axial":
            close("lambda", raw.cases[0].equation_multipliers[0], 200)
            close("support-a1", raw.cases[0].support_reactions[indices["a1", "UX"]], -200)
        if kind == "hinge":
            released = next(m for m in raw.members if m.entity_id == "e1").cases[0]
            close("released-theta", released.local_displacements[5], -0.1425)
            close("released-moment", released.end_actions[5], 0)
        requests.append((kind, request, expected, beam))
    root = Path(__file__).resolve().parents[2]
    report = dict(
        suite_version=SUITE_VERSION,
        solver_implementation_hash=implementation_hash(),
        postprocessor_implementation_hash=post_hash(),
        observations=observations,
        source_hashes={
            name: digest((root / name).read_bytes())
            for name in (
                "solvers/native/equal_adapter.py",
                "solvers/native/equal_verification.py",
                "postprocessing/equal_bundle.py",
            )
        },
    )
    receipt = VerificationReceipt(
        capabilities_hash=capabilities_hash(adapter.capabilities()),
        rule_ids=tuple(r.rule_id for r in adapter.capabilities().verified_rules),
        suite_version="native-equal-raw-before-post/1",
        evidence_hash=digest(json.dumps(report, sort_keys=True, separators=(",", ":")).encode()),
    )
    caps = adapter.capabilities()
    registry = SolverRegistry(
        (
            Registration(
                engine=ENGINE,
                engine_version=caps.engine_version,
                adapter_version=caps.adapter_version,
                postprocessor_version=None,
                factory=lambda: adapter,
                verify=lambda _: receipt,
                distribution="fea-backend",
            ),
        ),
        allowed_engines=(ENGINE,),
    )
    for kind, request, _, beam in requests:
        model = request.model
        plan_input = PlanInput.model_validate(
            dict(
                analysis=dict(
                    kind="linear_static",
                    case_ids=[c.id for c in model.load_cases],
                    output_fields=OUTPUTS,
                    wall_time_seconds=60,
                    memory_mib=256,
                ),
                solver=dict(allowed_engines=[ENGINE]),
                settings=dict(compiler=request.compiler.model_dump(mode="json"), postprocessing={}),
            )
        )
        plan = (
            Planner(registry)
            .preview(model, request.revision_id, content_hash(model), plan_input, ResourceLimits())
            .plan
        )
        if plan is None:
            raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Equal calibration plan failed")
        compiled = compile_model(
            model,
            CompileRequest(
                revision_id=request.revision_id,
                revision_hash=content_hash(model),
                settings=request.compiler,
            ),
        ).model
        assert compiled is not None
        production_raw = adapter.solve(adapter.prepare(compiled, plan), UUID(int=221))
        bundle = adapter.normalize_results(
            production_raw,
            ResultManifest(
                result_id=UUID(int=222),
                revision_id=plan.revision_id,
                plan_id=plan.plan_id,
                attempt_id=production_raw.attempt_id,
                engine=ENGINE,
                engine_version=caps.engine_version,
                adapter_version=caps.adapter_version,
                artifacts=(),
            ),
            model=compiled,
            plan=plan,
        )
        if bundle.quality != "passed" or bundle.normalization is None:
            raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Equal shared quality failed")
        for case_id in plan.request.case_ids:
            field = next(
                f
                for f in bundle.fields
                if f.entity_id == "b0" and f.case_id == case_id and f.field == "nodal_translation"
            )
            component = field.components[1 if beam else 0]
            if component is None:
                raise BackendError(
                    "CAPABILITY_VERIFICATION_FAILED", "Equal translation unavailable"
                )
            close("normalized/" + kind + "/" + case_id, component, references[kind, case_id])
        if kind == "axial":
            for node, expected_action in (("b0", -200), ("b1", 200)):
                field = next(
                    f
                    for f in bundle.fields
                    if f.entity_id == node and f.field == "constraint_force"
                )
                component = field.components[0]
                if component is None:
                    raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Equal action unavailable")
                close("constraint/" + node, component, expected_action)
    return report


def verify(adapter: SolverAdapter) -> VerificationReceipt:
    if not isinstance(adapter, NativeEqualAdapter):
        raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Wrong Equal implementation")
    report = verification_report(adapter)
    return VerificationReceipt(
        capabilities_hash=capabilities_hash(adapter.capabilities()),
        rule_ids=tuple(r.rule_id for r in adapter.capabilities().verified_rules),
        suite_version=SUITE_VERSION,
        evidence_hash=digest(
            json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ),
    )
