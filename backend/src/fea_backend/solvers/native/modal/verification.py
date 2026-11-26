"""Actual analytical startup verification for the advertised dense modal subset."""

import math
from typing import Any

import numpy as np

from fea_backend.domain.advanced3d import MassDefinition, ModalSettings
from fea_backend.domain.modal import ModalInput, ModalRawResult
from fea_backend.domain.planning import VerificationReceipt
from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal import verify_modal_result
from fea_backend.postprocessing.modal_inputs import contract_hash, freeze_modal_inputs
from fea_backend.solvers.base import SolverAdapter
from fea_backend.solvers.native.advanced3d.modal import solve_modal
from fea_backend.solvers.native.connected3d.building_benchmarks import benchmark
from fea_backend.solvers.native.connected3d.verification import POLICY, floor_benchmark
from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled


def verify(adapter: SolverAdapter) -> VerificationReceipt:
    from fea_backend.solvers.native.modal.planar_verification import verify_planar
    from fea_backend.solvers.registry import capabilities_hash

    observations: list[dict[str, Any]] = verify_planar(adapter)
    for name, doc, mass, count in (
        (
            "tip",
            benchmark_model(),
            MassDefinition(nodal=({"node_id": "node:j", "mass_kg": 1000},)),
            3,
        ),
        (
            "floor",
            floor_benchmark(),
            MassDefinition(
                nodal=tuple(dict(node_id=f"t{i}", mass_kg=100 * (i + 1)) for i in range(3))
            ),
            6,
        ),
        ("beam-shell", benchmark("frame-wall"), MassDefinition(element_self_mass=True), 12),
    ):
        model = compiled(doc, POLICY)
        if adapter.validate(model, ()):
            raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Modal startup model rejected")
        frozen = freeze_modal_inputs(
            model,
            ModalInput(case_id="modal:startup", mass=mass, settings=ModalSettings(modes=count)),
        )
        result = solve_modal(model, mass, frozen.analysis.settings).result
        quality = verify_modal_result(
            model, frozen, ModalRawResult(input_hash=contract_hash(frozen), result=result)
        )
        if quality.status != "passed":
            raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Modal startup quality rejected")
        if name == "tip":
            expected = [
                math.sqrt(k / 1000) / (2 * math.pi)
                for k in (3 * 200e9 * 4e-6 / 27, 3 * 200e9 * 8e-6 / 27, 200e9 * 0.01 / 3)
            ]
            if not np.allclose(
                [m.frequency_hz for m in result.modes], expected, rtol=1e-10, atol=0
            ):
                raise BackendError(
                    "CAPABILITY_VERIFICATION_FAILED", "Modal analytical frequencies differ"
                )
        expected_mass = (
            1000 if name == "tip" else 600 if name == "floor" else 2500 * (108 * 0.09 + 36 * 0.2)
        )
        if not math.isclose(
            sum(c.mass_kg for c in result.mass_contributions), expected_mass, rel_tol=1e-12
        ):
            raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Modal analytical mass differs")
        observations.append(
            dict(name=name, modes=len(result.modes), mass=expected_mass, quality="passed")
        )
    import json

    caps = adapter.capabilities()
    # Exercise actual preparation/raw/independent normalization as well as the
    # analytical kernels. This synthetic plan is never persisted or advertised.
    from uuid import UUID

    from fea_backend.application.analysis_plans.planner import plan_hash
    from fea_backend.domain.capabilities import collect_requirements
    from fea_backend.domain.compilation import CompileRequest
    from fea_backend.domain.contracts import AnalysisPlan, ModalBundle, PlanInput, ResultManifest
    from fea_backend.domain.models import CanonicalModel
    from fea_backend.domain.planning import PlanExecution, ResourceLimits
    from fea_backend.domain.serialization import content_hash
    from fea_backend.preprocessing.compiler import compile_model

    canonical = CanonicalModel.model_validate(benchmark_model())
    compilation = compile_model(
        canonical,
        CompileRequest(
            revision_id=UUID(int=24), revision_hash=content_hash(canonical), settings=POLICY
        ),
    )
    assert compilation.model is not None
    model = compilation.model
    request = PlanInput.model_validate(
        dict(
            analysis=dict(
                kind="modal",
                case_ids=["modal:startup"],
                output_fields=["modal_summary", "modal_shape"],
                wall_time_seconds=60.0,
                memory_mib=512.0,
            ),
            settings=dict(
                compiler=POLICY.model_dump(mode="json"),
                modal=dict(
                    case_id="modal:startup",
                    mass=dict(nodal=[dict(node_id="node:j", mass_kg=1000)]),
                    settings=dict(modes=3),
                ),
            ),
        )
    )
    assert request.settings.modal is not None
    frozen = freeze_modal_inputs(model, request.settings.modal)
    provisional = VerificationReceipt(
        capabilities_hash=capabilities_hash(caps),
        rule_ids=tuple(r.rule_id for r in caps.verified_rules),
        suite_version="native-modal-startup/1",
        evidence_hash=digest(b"startup-fixture"),
    )
    plan = AnalysisPlan(
        plan_id=UUID(int=1),
        revision_id=model.revision_id,
        revision_hash=model.revision_hash,
        plan_hash="",
        request=request.analysis,
        solver=caps,
        execution=PlanExecution(
            modal=frozen,
            compiler_version=model.compiler_version,
            validator_version=compilation.report.validator_version,
            compiled_hash=model.compiled_hash,
            mesh_provenance=model.plugin_provenance,
            settings=request.settings,
            requirements=collect_requirements(canonical, request.analysis, request.settings),
            case_dag=(),
            budgets=ResourceLimits(),
            postprocessor_version="native-modal-quality/1",
            result_stage="modal",
            recovery_version="native-modal-quality/1",
            result_schema_version="fea-modal-raw/1",
            rule_id=caps.verified_rules[0].rule_id,
            verification=provisional,
            test_only=True,
        ),
    )
    plan = plan.model_copy(update={"plan_hash": plan_hash(plan)})
    raw = adapter.solve(adapter.prepare(model, plan), UUID(int=2))
    bundle = adapter.normalize_results(
        raw,
        ResultManifest(
            result_id=UUID(int=3),
            revision_id=model.revision_id,
            plan_id=plan.plan_id,
            attempt_id=raw.attempt_id,
            engine=caps.engine,
            engine_version=caps.engine_version,
            adapter_version=caps.adapter_version,
            artifacts=(),
        ),
        model=model,
        plan=plan,
    )
    if (
        not isinstance(bundle, ModalBundle)
        or bundle.quality != "passed"
        or len(bundle.normalization.summary.modes) != 3
    ):
        raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Modal adapter roundtrip failed")
    observations.append(dict(name="adapter-roundtrip", modes=3, quality="passed"))
    return VerificationReceipt(
        capabilities_hash=capabilities_hash(caps),
        rule_ids=tuple(r.rule_id for r in caps.verified_rules),
        suite_version="native-modal-startup/1",
        evidence_hash=digest(json.dumps(observations, sort_keys=True).encode()),
    )
