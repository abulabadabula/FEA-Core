"""Independent EB/truss references and real normalization before advertising XY diaphragm."""

import json
import math
from pathlib import Path
from typing import Any
from uuid import UUID

from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import PlanInput, ResultManifest
from fea_backend.domain.diaphragm_results import DiaphragmSolveRequest
from fea_backend.domain.planning import ResourceLimits, VerificationReceipt
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.errors import BackendError
from fea_backend.postprocessing.diaphragm import check_diaphragm, checker_hash
from fea_backend.postprocessing.version import implementation_hash as post_hash
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.base import SolverAdapter
from fea_backend.solvers.native.diaphragm import implementation_hash, solve_diaphragm
from fea_backend.solvers.native.diaphragm_adapter import ENGINE, OUTPUTS, NativeDiaphragmAdapter
from fea_backend.solvers.registry import Registration, SolverRegistry, capabilities_hash

SUITE_VERSION = "native-xy-diaphragm-analytic-acceptance/1"
KINDS = (
    "eccentric",
    "aligned",
    "settlement",
    "rotation",
    "fixed",
    "released",
    "mixed",
    "support-couple",
    "groups",
    "uniform-local",
    "uniform-global",
    "self-weight",
)


def benchmark_model(dy: float = 2) -> dict[str, Any]:
    return dict(
        schema_version="fea-model/1.0",
        dimension=2,
        coordinate_system=dict(plane="XY", up_axis="Y"),
        nodes=[
            dict(id="a0", coordinates=[0, 0, 0]),
            dict(id="r", coordinates=[0, 1, 0]),
            dict(id="a1", coordinates=[2, dy, 0]),
            dict(id="s", coordinates=[2, dy + 1, 0]),
        ],
        materials=[dict(id="m", E=1000)],
        sections=[dict(id="sec", kind="frame2d", material_id="m", A=1, Iz=1)],
        elements=[
            dict(id="e0", kind="frame2d", node_ids=["a0", "r"], section_id="sec"),
            dict(id="e1", kind="frame2d", node_ids=["a1", "s"], section_id="sec"),
        ],
        supports=[dict(node_id=n, fixed_dofs=["UX", "UY", "RZ"]) for n in ("a0", "a1")],
        constraints=[
            dict(
                id="floor",
                kind="Diaphragm",
                node_ids=["r", "s"],
                dofs=["UX", "UY"],
                diaphragm=dict(plane="XY", reference_node_id="r"),
            )
        ],
        load_patterns=[dict(id="p", name="Acceptance", self_weight_multiplier=0)],
        loads=[
            dict(
                id="f",
                kind="nodal",
                pattern_id="p",
                target_id="r",
                force=[0, 0, 0],
                moment=[0, 0, 100],
            )
        ],
        load_cases=[dict(id="c", kind="linear_static", patterns=[dict(pattern_id="p", factor=1)])],
    )


def benchmark_request(kind: str = "eccentric") -> DiaphragmSolveRequest:
    model = benchmark_model(0 if kind == "aligned" else 2)
    compiler: dict[str, Any] = dict(constraint_policy="diaphragm_xy_2d")
    if kind in {"settlement", "rotation", "fixed", "support-couple"}:
        given = {
            "settlement": [("s", "UY", 0.02)],
            "rotation": [("r", "RZ", 0.01)],
            "fixed": [("r", "UX", 0.005), ("r", "UY", 0.02), ("r", "RZ", 0.01)],
            "support-couple": [("s", "UX", 0.01)],
        }[kind]
        supports = {
            "settlement": [("s", ["UY"])],
            "rotation": [("r", ["RZ"])],
            "fixed": [("r", ["UX", "UY", "RZ"]), ("s", ["RZ"])],
            "support-couple": [("r", ["UX"]), ("s", ["UX"])],
        }[kind]
        compiler["prescribed_displacements"] = [
            dict(node_id=n, dof=d, value=v) for n, d, v in given
        ]
        model["supports"] += [dict(node_id=n, fixed_dofs=d) for n, d in supports]
    if kind == "settlement":
        model["load_cases"].append(
            dict(id="reverse", kind="linear_static", patterns=[dict(pattern_id="p", factor=-0.5)])
        )
    if kind == "released":
        model["elements"][1]["releases_j"] = ["RZ"]
        model["supports"].append(dict(node_id="s", fixed_dofs=["RZ"]))
    if kind == "mixed":
        model["sections"].append(dict(id="truss", kind="truss2d", material_id="m", A=1))
        model["elements"][1].update(kind="truss2d", section_id="truss")
        model["supports"][1]["fixed_dofs"] = ["UX", "UY"]
    if kind == "groups":
        other = benchmark_model(0)
        for node in other["nodes"]:
            node["id"] = "g2:" + node["id"]
            node["coordinates"][0] += 10
        for element in other["elements"]:
            element["id"] = "g2:" + element["id"]
            element["node_ids"] = ["g2:" + v for v in element["node_ids"]]
        for support in other["supports"]:
            support["node_id"] = "g2:" + support["node_id"]
        for constraint in other["constraints"]:
            constraint["id"] = "g2:" + constraint["id"]
            constraint["node_ids"] = ["g2:" + v for v in constraint["node_ids"]]
            constraint["diaphragm"]["reference_node_id"] = "g2:r"
        for load in other["loads"]:
            load["id"] = "g2:" + load["id"]
            load["target_id"] = "g2:" + load["target_id"]
        for collection in ("nodes", "elements", "supports", "constraints", "loads"):
            model[collection] += other[collection]
    if kind.startswith("uniform-"):
        model["loads"].append(
            dict(
                id="udl",
                kind="uniform_frame",
                pattern_id="p",
                target_id="e1",
                coordinate_system=kind.split("-")[1],
                value=[-10, 0, 0] if kind == "uniform-local" else [0, -10, 0],
            )
        )
    if kind == "self-weight":
        model["materials"][0]["mass_density"] = 1
        model["gravity"] = [0, -10, 0]
        model["load_patterns"][0]["self_weight_multiplier"] = 1
    return DiaphragmSolveRequest.model_validate(
        dict(model=model, compiler=compiler, revision_id=str(UUID(int=2210)), member_stations=11)
    )


def references(kind: str) -> list[tuple[str, str, str, float]]:
    theta = {
        "aligned": 1 / 36,
        "settlement": 0.007,
        "rotation": 0.01,
        "fixed": 0.01,
        "mixed": 1 / 30,
        "support-couple": -0.005,
        "uniform-local": 19 / 3600,
        "uniform-global": 19 / 3600,
    }.get(kind, 1 / 180)
    values = [("c", "r", "RZ", theta)]
    ux = {
        "aligned": -1 / 90,
        "mixed": -1 / 12,
        "support-couple": 0.01,
        "fixed": -0.015,
        "uniform-local": -19 / 1800,
        "uniform-global": -19 / 1800,
    }.get(kind, -2 * theta)
    uy = {
        "rotation": 0.01,
        "fixed": 0.04,
        "settlement": 0.02,
        "support-couple": -0.005,
        "self-weight": 1 / 1800,
        "uniform-local": 1 / 360,
        "uniform-global": 1 / 360,
    }.get(kind, theta)
    values += [("c", "s", "UX", ux), ("c", "s", "UY", uy)]
    if kind == "settlement":
        values += [("reverse", "r", "RZ", -0.0005), ("reverse", "s", "UY", 0.02)]
    if kind == "groups":
        values.append(("c", "g2:r", "RZ", 1 / 36))
    return values


def verification_report(adapter: NativeDiaphragmAdapter) -> dict[str, Any]:
    adapter.initialize()
    observations: list[dict[str, object]] = []

    def close(name: str, observed: float, expected: float) -> None:
        if not math.isfinite(observed) or not math.isclose(
            observed, expected, rel_tol=3e-11, abs_tol=1e-10
        ):
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "Diaphragm independent acceptance failed"
            )
        observations.append(dict(name=name, observed=observed, expected=expected))

    for kind in KINDS:
        request = benchmark_request(kind)
        raw = solve_diaphragm(request)
        if check_diaphragm(request, raw).quality.status != "passed":
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "Independent diaphragm raw check failed"
            )
        dofs: dict[tuple[str, str], int] = {
            (d.node_id, d.dof): d.index for d in raw.dof_map.entries
        }
        cases = {c.case_id: c for c in raw.cases}
        for case, node, dof, target in references(kind):
            close(
                kind + "/" + case + "/" + node + "/" + dof,
                cases[case].displacements[dofs[node, dof]],
                target,
            )
        if kind == "eccentric":
            close("lambda-X", raw.cases[0].equation_multipliers[0], -100 / 3)
            close(
                "reference-constraint-moment",
                raw.cases[0].constraint_forces[dofs["r", "RZ"]],
                -700 / 9,
            )
        if kind == "rotation":
            close("reference-support-moment", raw.cases[0].support_reactions[dofs["r", "RZ"]], 80)
        if kind == "released":
            member = next(m for m in raw.members if m.entity_id == "e1").cases[0]
            close("released-internal-theta", member.local_displacements[5], 1 / 60)
            close("released-end-moment", member.end_actions[5], 0)
    root = Path(__file__).resolve().parents[2]
    report = dict(
        suite_version=SUITE_VERSION,
        solver_implementation_hash=implementation_hash(),
        checker_implementation_hash=checker_hash(),
        postprocessor_implementation_hash=post_hash(),
        observations=observations,
        source_hashes={
            name: digest((root / name).read_bytes())
            for name in (
                "solvers/native/diaphragm_adapter.py",
                "solvers/native/diaphragm_verification.py",
                "postprocessing/diaphragm_bundle.py",
            )
        },
    )
    caps = adapter.capabilities()
    receipt = VerificationReceipt(
        capabilities_hash=capabilities_hash(caps),
        rule_ids=tuple(r.rule_id for r in caps.verified_rules),
        suite_version="native-diaphragm-raw-before-post/1",
        evidence_hash=digest(json.dumps(report, sort_keys=True, separators=(",", ":")).encode()),
    )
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
    for kind in KINDS:
        request = benchmark_request(kind)
        model = request.model
        requested = PlanInput.model_validate(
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
            .preview(model, request.revision_id, content_hash(model), requested, ResourceLimits())
            .plan
        )
        if plan is None:
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "Diaphragm calibration plan unavailable"
            )
        assert plan.execution is not None
        compiled = compile_model(
            model,
            CompileRequest(
                revision_id=request.revision_id,
                revision_hash=content_hash(model),
                settings=plan.execution.settings.compiler,
            ),
        ).model
        assert compiled is not None
        production = adapter.solve(adapter.prepare(compiled, plan), UUID(int=2211))
        bundle = adapter.normalize_results(
            production,
            ResultManifest(
                result_id=UUID(int=2212),
                revision_id=plan.revision_id,
                plan_id=plan.plan_id,
                attempt_id=production.attempt_id,
                engine=ENGINE,
                engine_version=caps.engine_version,
                adapter_version=caps.adapter_version,
                artifacts=(),
            ),
            model=compiled,
            plan=plan,
        )
        if bundle.quality != "passed":
            raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Diaphragm shared quality failed")
        for case, node, dof, target in references(kind):
            field = "nodal_rotation" if dof == "RZ" else "nodal_translation"
            row = next(
                r
                for r in bundle.fields
                if r.case_id == case and r.entity_id == node and r.field == field
            )
            component = row.components[2 if dof == "RZ" else 0 if dof == "UX" else 1]
            if component is None:
                raise BackendError(
                    "CAPABILITY_VERIFICATION_FAILED", "Diaphragm translation/rotation missing"
                )
            close("normalized/" + kind + "/" + case + "/" + node + "/" + dof, component, target)
        if kind == "eccentric":
            row = next(
                r
                for r in bundle.fields
                if r.case_id == "c" and r.entity_id == "r" and r.field == "constraint_moment"
            )
            component = row.components[2]
            if component is None:
                raise BackendError(
                    "CAPABILITY_VERIFICATION_FAILED", "Reference diaphragm moment unavailable"
                )
            close("normalized-reference-moment", component, -700 / 9)
            row = next(
                r for r in bundle.fields if r.entity_id == "s" and r.field == "constraint_moment"
            )
            if row.availability[2]:
                raise BackendError(
                    "CAPABILITY_VERIFICATION_FAILED",
                    "Independent slave rotation cannot have a diaphragm moment",
                )
    return report


def verify(adapter: SolverAdapter) -> VerificationReceipt:
    if not isinstance(adapter, NativeDiaphragmAdapter):
        raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Wrong diaphragm adapter")
    report = verification_report(adapter)
    return VerificationReceipt(
        capabilities_hash=capabilities_hash(adapter.capabilities()),
        rule_ids=tuple(r.rule_id for r in adapter.capabilities().verified_rules),
        suite_version=SUITE_VERSION,
        evidence_hash=digest(
            json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ),
    )
