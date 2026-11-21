"""Diaphragm raw binding, independent quality gate and shared queryable source rows."""

import json

from fea_backend.domain.contracts import (
    AnalysisModel,
    AnalysisPlan,
    RawResult,
    ResultBundle,
    ResultManifest,
)
from fea_backend.domain.diaphragm_results import DiaphragmSolveRequest
from fea_backend.domain.models import CanonicalModel
from fea_backend.errors import BackendError
from fea_backend.postprocessing.affine_bundle import finish_affine
from fea_backend.postprocessing.diaphragm import check_diaphragm
from fea_backend.postprocessing.version import VERSION, implementation_hash


def normalize_diaphragm(
    raw: RawResult, manifest: ResultManifest, model: AnalysisModel, plan: AnalysisPlan
) -> ResultBundle:
    from fea_backend.solvers.native.diaphragm_adapter import (
        DiaphragmOptions,
        NativeDiaphragmAdapter,
    )

    data = raw.diaphragm_data
    assert data is not None and plan.execution is not None
    settings = plan.execution.settings.postprocessing
    assert settings is not None
    execution, result = plan.execution, data.result
    if (
        (
            manifest.revision_id,
            manifest.plan_id,
            manifest.attempt_id,
            manifest.engine,
            manifest.engine_version,
            manifest.adapter_version,
        )
        != (
            model.revision_id,
            plan.plan_id,
            raw.attempt_id,
            plan.solver.engine,
            plan.solver.engine_version,
            plan.solver.adapter_version,
        )
        or (
            data.revision_id,
            data.plan_id,
            data.plan_hash,
            data.engine,
            data.engine_version,
            data.adapter_version,
            data.recovery_version,
        )
        != (
            model.revision_id,
            plan.plan_id,
            plan.plan_hash,
            plan.solver.engine,
            plan.solver.engine_version,
            plan.solver.adapter_version,
            execution.recovery_version,
        )
        or data.schema_version != execution.result_schema_version
        or tuple(c.case_id for c in result.cases) != plan.request.case_ids
        or result.revision_hash != model.revision_hash
        or result.compiled_hash != model.compiled_hash
        or result.dof_map != model.dof_map
        or result.nodes != model.nodes
        or result.reduction != model.diaphragm_reduction
        or raw.fields
    ):
        raise BackendError(
            "RESULT_BINDING_INVALID", "Diaphragm raw/manifest differs from frozen model/plan"
        )
    if settings.version != VERSION or settings.implementation_hash != implementation_hash():
        raise BackendError(
            "PINNED_POSTPROCESSOR_UNAVAILABLE", "Frozen Diaphragm postprocessor differs"
        )
    # Recheck scope/options even when normalization is called directly outside the adapter.
    NativeDiaphragmAdapter().prepare(model, plan)
    options = DiaphragmOptions.parse(execution.settings.solver_options)
    request = DiaphragmSolveRequest(
        model=CanonicalModel.model_validate(json.loads(model.canonical_snapshot)["model"]),
        revision_id=model.revision_id,
        compiler=execution.settings.compiler,
        case_ids=plan.request.case_ids,
        **options.model_dump(),
    )
    quality = check_diaphragm(request, result, settings.policy).quality
    participating = {
        i for e in result.reduction.equations for i in (e.slave_index, e.reference_index)
    }
    participating.update(
        e.rotation_index for e in result.reduction.equations if e.rotation_coefficient != 0
    )
    return finish_affine(
        raw, manifest, model, plan, result.cases, result.members, quality, participating
    )
