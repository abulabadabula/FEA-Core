"""Real frozen-plan normalization acceptance before the outer registry can advertise."""

import json
import math
from importlib.metadata import version
from typing import Any
from uuid import UUID

from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import PlanInput, ResultManifest
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits, VerificationReceipt
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.plane_adapter import NativePlaneAdapter
from fea_backend.solvers.native.plane_mixed_verification import benchmark_mixed
from fea_backend.solvers.registry import Registration, SolverRegistry, capabilities_hash


def post_observations(
    adapter: NativePlaneAdapter, raw_report: dict[str, Any]
) -> list[dict[str, object]]:
    # This local planning registry consumes actual, already completed raw references.
    # The outer production registry receives nothing until all post checks pass too.
    raw_receipt = VerificationReceipt(
        capabilities_hash=capabilities_hash(adapter.capabilities()),
        rule_ids=tuple(r.rule_id for r in adapter.capabilities().verified_rules),
        suite_version="native-plane-raw-before-post/1",
        evidence_hash=digest(
            json.dumps(raw_report, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ),
    )
    registry = SolverRegistry(
        (
            Registration(
                engine="native-plane-2d",
                engine_version=version("fea-backend"),
                adapter_version=adapter.capabilities().adapter_version,
                postprocessor_version=None,
                factory=lambda: adapter,
                verify=lambda _: raw_receipt,
                distribution="fea-backend",
            ),
        ),
        allowed_engines=("native-plane-2d",),
    )
    observations: list[dict[str, object]] = []
    from fea_backend.solvers.native.plane_verification import benchmark_model

    for topology, mode, kind, release in (
        ("cst", "plane-stress", "", ""),
        ("q4", "plane-strain", "", ""),
        ("cst", "plane-strain", "truss2d", ""),
        ("q4", "plane-stress", "frame2d", ""),
        ("q4", "plane-stress", "frame2d", "one"),
        ("q4", "plane-stress", "frame2d", "both"),
    ):
        value = (
            benchmark_mixed(topology, mode, kind, release)
            if kind
            else benchmark_model(topology, mode)
        )
        value["load_cases"].append(
            dict(id="case:2", kind="linear_static", patterns=[dict(pattern_id="p", factor=-2)])
        )
        canonical = CanonicalModel.model_validate(value)
        outputs = ["nodal_translation", "support_force", "plane_stress", "plane_strain"]
        if kind:
            outputs += ["nodal_rotation", "support_moment", "member_force", "member_displacement"]
        request = PlanInput.model_validate(
            dict(
                analysis=dict(
                    kind="linear_static",
                    case_ids=["case:1", "case:2"],
                    output_fields=outputs,
                    wall_time_seconds=60,
                    memory_mib=256,
                ),
                solver=dict(allowed_engines=["native-plane-2d"]),
                settings=dict(
                    solver_options=[dict(name="member_stations", value=5)],
                    postprocessing=dict(
                        combinations=[
                            dict(
                                id="post:four",
                                terms=[
                                    dict(case_id="case:1", factor=2),
                                    dict(case_id="case:2", factor=-1),
                                ],
                            )
                        ],
                        envelopes=[dict(id="post:env", case_ids=["case:1", "case:2", "post:four"])],
                    ),
                ),
            )
        )
        preview = Planner(registry).preview(
            canonical, UUID(int=20), content_hash(canonical), request, ResourceLimits()
        )
        plan = preview.plan
        if plan is None or plan.execution is None:
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "Derived plane reference could not be planned"
            )
        model = compile_model(
            canonical,
            CompileRequest(
                revision_id=plan.revision_id,
                revision_hash=plan.revision_hash,
                settings=plan.execution.settings.compiler,
            ),
        ).model
        assert model is not None
        raw = adapter.solve(adapter.prepare(model, plan), UUID(int=122))
        manifest = ResultManifest(
            result_id=UUID(int=222),
            revision_id=plan.revision_id,
            plan_id=plan.plan_id,
            attempt_id=raw.attempt_id,
            engine=plan.solver.engine,
            engine_version=plan.solver.engine_version,
            adapter_version=plan.solver.adapter_version,
            artifacts=(),
        )
        bundle = adapter.normalize_results(raw, manifest, model=model, plan=plan)
        if bundle.quality != "passed":
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "Derived plane independent quality failed"
            )
        label = f"post/{topology}/{mode}/{kind}/{release}"
        midpoint_checked = not bool(release)
        for row in bundle.fields:
            if row.case_id != "post:four":
                continue
            expected: float | None = None
            if row.field == "plane_stress":
                expected = 0 if release else 4800
            elif row.field == "member_force" and not release:
                expected = 4 * (10.92 if mode == "plane-strain" else 12)
            elif (
                row.field == "member_displacement"
                and release
                and row.station is not None
                and math.isclose(row.station, 0.5, abs_tol=1e-12)
            ):
                midpoint_checked = True
                expected = -4000 / (200e9 * 1e-5) * (5 / 384 if release == "both" else 1 / 192)
            if expected is not None:
                observed = (
                    row.components[1] if row.field == "member_displacement" else row.components[0]
                )
                if observed is None or not math.isclose(
                    observed, expected, rel_tol=3e-11, abs_tol=1e-12 if row.unit == "m" else 1e-7
                ):
                    raise BackendError(
                        "CAPABILITY_VERIFICATION_FAILED", "Derived plane analytical field differs"
                    )
                observations.append(
                    dict(name=label + "/" + row.field, observed=observed, expected=expected)
                )
        if not midpoint_checked:
            raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Released midpoint missing")
        assert bundle.normalization is not None
        envelopes = [
            e
            for e in bundle.normalization.envelopes
            if e.field == "plane_stress" and e.component == "SXX"
        ]
        if len(envelopes) != (2 if topology == "cst" else 4) or any(
            e.point_index is None
            or e.minimum is None
            or e.maximum is None
            or not math.isclose(e.minimum.value, 0 if release else -2400, abs_tol=1e-7)
            or not math.isclose(e.maximum.value, 0 if release else 4800, abs_tol=1e-7)
            for e in envelopes
        ):
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "Plane envelope point acceptance failed"
            )
        observations.append(
            dict(
                name=label + "/envelope_points",
                observed=len(envelopes),
                expected=2 if topology == "cst" else 4,
            )
        )
    return observations
