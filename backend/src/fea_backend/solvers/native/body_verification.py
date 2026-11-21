"""Independent EB/truss references and real normalization before advertising planar rigid Body."""

import json
import math
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID

from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.domain.body_results import BodySolveRequest
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import PlanInput, ResultManifest
from fea_backend.domain.planning import ResourceLimits, VerificationReceipt
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.errors import BackendError
from fea_backend.postprocessing.body import check_body, checker_hash
from fea_backend.postprocessing.version import implementation_hash as post_hash
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.base import SolverAdapter
from fea_backend.solvers.native.body import implementation_hash, solve_body
from fea_backend.solvers.native.body_adapter import ENGINE, OUTPUTS, NativeBodyAdapter
from fea_backend.solvers.registry import Registration, SolverRegistry, capabilities_hash

SUITE_VERSION = "native-rigid-body-analytic-acceptance/1"
REVISION = "00000000-0000-0000-0000-0000000008ac"


def columns(dx: float = 2, dy: float = 2) -> dict[str, Any]:
    return dict(
        schema_version="fea-model/1.0",
        dimension=2,
        coordinate_system=dict(plane="XY", up_axis="Y"),
        nodes=[
            dict(id="a0", coordinates=[0, 0, 0]),
            dict(id="r", coordinates=[0, 1, 0]),
            dict(id="a1", coordinates=[dx, dy, 0]),
            dict(id="s", coordinates=[dx, dy + 1, 0]),
        ],
        materials=[dict(id="m", E=1000)],
        sections=[dict(id="sec", kind="frame2d", material_id="m", A=1, Iz=1)],
        elements=[
            dict(id="e0", kind="frame2d", node_ids=["a0", "r"], section_id="sec"),
            dict(id="e1", kind="frame2d", node_ids=["a1", "s"], section_id="sec"),
        ],
        supports=[
            dict(node_id="a0", fixed_dofs=["UX", "UY", "RZ"]),
            dict(node_id="a1", fixed_dofs=["UX", "UY", "RZ"]),
        ],
        constraints=[
            dict(
                id="floor",
                kind="Body",
                node_ids=["r", "s"],
                dofs=["UX", "UY", "RZ"],
                body=dict(reference_node_id="r"),
            )
        ],
        load_patterns=[dict(id="p", name="moment", self_weight_multiplier=0)],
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


def request(model: dict[str, Any] | None = None) -> dict[str, Any]:
    return dict(
        model=model or columns(),
        revision_id=REVISION,
        compiler=dict(constraint_policy="body_rigid_offline"),
    )


def _benchmark_payloads() -> Iterator[
    tuple[str, dict[str, Any], dict[str, list[tuple[str, str, float]]]]
]:
    yield (
        "eccentric",
        request(),
        dict(
            c=[
                ("r", "RZ", 1 / 280),
                ("r", "UX", 1 / 560),
                ("s", "UX", -3 / 560),
                ("s", "UY", 1 / 280),
                ("s", "RZ", 1 / 280),
            ]
        ),
    )
    yield (
        "aligned",
        request(columns(dy=0)),
        dict(
            c=[("r", "RZ", 1 / 40), ("s", "UX", -1 / 80), ("s", "UY", 1 / 40), ("s", "RZ", 1 / 40)]
        ),
    )
    given = request()
    given["model"]["supports"].append(dict(node_id="r", fixed_dofs=["RZ"]))
    given["compiler"]["prescribed_displacements"] = [dict(node_id="r", dof="RZ", value=0.01)]
    yield (
        "rotation",
        given,
        dict(c=[("r", "RZ", 0.01), ("s", "UX", -0.015), ("s", "UY", 0.01), ("s", "RZ", 0.01)]),
    )
    settlement = request()
    settlement["model"]["supports"].append(dict(node_id="s", fixed_dofs=["UY"]))
    settlement["compiler"]["prescribed_displacements"] = [dict(node_id="s", dof="UY", value=0.02)]
    settlement["model"]["load_cases"].append(
        dict(id="reverse", kind="linear_static", patterns=[dict(pattern_id="p", factor=-0.5)])
    )
    yield (
        "settlement",
        settlement,
        dict(
            c=[("r", "RZ", 7 / 1500), ("s", "UY", 0.02)],
            reverse=[("r", "RZ", -1 / 3000), ("s", "UY", 0.02)],
        ),
    )
    fixed = request()
    fixed["model"]["supports"].append(dict(node_id="r", fixed_dofs=["UX", "UY", "RZ"]))
    fixed["compiler"]["prescribed_displacements"] = [
        dict(node_id="r", dof=d, value=v) for d, v in (("UX", 0.005), ("UY", 0.02), ("RZ", 0.01))
    ]
    yield (
        "fully-prescribed",
        fixed,
        dict(c=[("s", "UX", -0.015), ("s", "UY", 0.04), ("s", "RZ", 0.01)]),
    )
    released = request()
    released["model"]["elements"][1]["releases_j"] = ["RZ"]
    yield (
        "released",
        released,
        dict(
            c=[
                ("r", "RZ", 1 / 180),
                ("s", "RZ", 1 / 180),
                ("s", "UX", -1 / 90),
                ("s", "UY", 1 / 180),
            ]
        ),
    )
    for kind in ("uniform-local", "uniform-global", "self-weight"):
        req = request()
        if kind == "self-weight":
            req["model"]["materials"][0]["mass_density"] = 1
            req["model"]["gravity"] = [0, -10, 0]
            req["model"]["load_patterns"][0]["self_weight_multiplier"] = 1
        else:
            req["model"]["loads"].append(
                dict(
                    id="udl",
                    kind="uniform_frame",
                    pattern_id="p",
                    target_id="e1",
                    coordinate_system=kind.split("-")[1],
                    value=[-10, 0, 0] if kind == "uniform-local" else [0, -10, 0],
                )
            )
        theta = 1 / 280 if kind == "self-weight" else 19 / 5600
        yield (
            kind,
            req,
            dict(
                c=[
                    ("r", "RZ", theta),
                    ("s", "UX", -1.5 * theta),
                    ("s", "UY", -1 / 700 if kind == "self-weight" else 1 / 1120),
                ]
            ),
        )
    yield (
        "coincident-weld",
        request(columns(dx=0, dy=0)),
        dict(c=[("r", "RZ", 0.05), ("s", "RZ", 0.05), ("s", "UX", -0.025)]),
    )
    grouped = request()
    other = columns(dy=0)
    for node in other["nodes"]:
        node["id"] = "g2:" + node["id"]
        node["coordinates"][0] += 10
    for e in other["elements"]:
        e["id"] = "g2:" + e["id"]
        e["node_ids"] = ["g2:" + n for n in e["node_ids"]]
    for v in other["supports"]:
        v["node_id"] = "g2:" + v["node_id"]
    for c in other["constraints"]:
        c["id"] = "g2:" + c["id"]
        c["node_ids"] = ["g2:" + n for n in c["node_ids"]]
        c["body"]["reference_node_id"] = "g2:r"
    for load in other["loads"]:
        load["id"] = "g2:" + load["id"]
        load["target_id"] = "g2:" + load["target_id"]
    for name in ("nodes", "elements", "supports", "constraints", "loads"):
        grouped["model"][name] += other[name]
    yield (
        "groups",
        grouped,
        dict(c=[("r", "RZ", 1 / 280), ("g2:r", "RZ", 1 / 40), ("g2:s", "RZ", 1 / 40)]),
    )
    mixed = request()
    m = mixed["model"]
    m["nodes"] += [dict(id="t0", coordinates=[10, 0, 0]), dict(id="t1", coordinates=[10, 1, 0])]
    m["sections"].append(dict(id="truss", kind="truss2d", material_id="m", A=1))
    m["elements"].append(dict(id="e2", kind="truss2d", node_ids=["t0", "t1"], section_id="truss"))
    m["supports"] += [
        dict(node_id="t0", fixed_dofs=["UX", "UY"]),
        dict(node_id="t1", fixed_dofs=["UX"]),
    ]
    m["loads"].append(
        dict(
            id="f2",
            kind="nodal",
            pattern_id="p",
            target_id="t1",
            force=[0, 20, 0],
            moment=[0, 0, 0],
        )
    )
    yield "mixed", mixed, dict(c=[("r", "RZ", 1 / 280), ("s", "RZ", 1 / 280), ("t1", "UY", 0.02)])


KINDS = (
    "eccentric",
    "aligned",
    "rotation",
    "settlement",
    "fully-prescribed",
    "released",
    "uniform-local",
    "uniform-global",
    "self-weight",
    "coincident-weld",
    "groups",
    "mixed",
)


def benchmark_request(kind: str = "eccentric") -> BodySolveRequest:
    for name, req, _ in _benchmark_payloads():
        if name == kind:
            req["compiler"]["constraint_policy"] = "body_rigid_2d"
            req["member_stations"] = 11
            return BodySolveRequest.model_validate(req)
    raise ValueError("Unknown Body benchmark")


def references(kind: str) -> list[tuple[str, str, str, float]]:
    for name, _, values in _benchmark_payloads():
        if name == kind:
            return [
                (case, node, dof, value)
                for case, entries in values.items()
                for node, dof, value in entries
            ]
    raise ValueError("Unknown Body benchmark")


def verification_report(adapter: NativeBodyAdapter) -> dict[str, Any]:
    adapter.initialize()
    observations: list[dict[str, object]] = []

    def close(name: str, observed: float, expected: float) -> None:
        if not math.isfinite(observed) or not math.isclose(
            observed, expected, rel_tol=3e-11, abs_tol=1e-10
        ):
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "Body independent acceptance failed"
            )
        observations.append(dict(name=name, observed=observed, expected=expected))

    for kind in KINDS:
        request = benchmark_request(kind)
        raw = solve_body(request)
        if check_body(request, raw).quality.status != "passed":
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "Independent body raw check failed"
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
            close("lambda-X", raw.cases[0].equation_multipliers[0], -300 / 7)
            close(
                "reference-constraint-moment",
                raw.cases[0].constraint_forces[dofs["r", "RZ"]],
                -75.0,
            )
        if kind == "rotation":
            close("reference-support-moment", raw.cases[0].support_reactions[dofs["r", "RZ"]], 180)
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
                "solvers/native/body_adapter.py",
                "solvers/native/body_verification.py",
                "postprocessing/body_bundle.py",
            )
        },
    )
    caps = adapter.capabilities()
    receipt = VerificationReceipt(
        capabilities_hash=capabilities_hash(caps),
        rule_ids=tuple(r.rule_id for r in caps.verified_rules),
        suite_version="native-body-raw-before-post/1",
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
                "CAPABILITY_VERIFICATION_FAILED", "Body calibration plan unavailable"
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
            raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Body shared quality failed")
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
                    "CAPABILITY_VERIFICATION_FAILED", "Body translation/rotation missing"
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
                    "CAPABILITY_VERIFICATION_FAILED", "Reference body moment unavailable"
                )
            close("normalized-reference-moment", component, -75.0)
            row = next(
                r for r in bundle.fields if r.entity_id == "s" and r.field == "constraint_moment"
            )
            if not row.availability[2] or row.components[2] is None:
                raise BackendError(
                    "CAPABILITY_VERIFICATION_FAILED",
                    "Rigid Body slave moment must be available",
                )
            component = row.components[2]
            assert component is not None
            close("normalized-slave-moment", component, -125 / 7)
    return report


def verify(adapter: SolverAdapter) -> VerificationReceipt:
    if not isinstance(adapter, NativeBodyAdapter):
        raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Wrong body adapter")
    report = verification_report(adapter)
    return VerificationReceipt(
        capabilities_hash=capabilities_hash(adapter.capabilities()),
        rule_ids=tuple(r.rule_id for r in adapter.capabilities().verified_rules),
        suite_version=SUITE_VERSION,
        evidence_hash=digest(
            json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ),
    )
