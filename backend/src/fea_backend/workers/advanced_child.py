"""Private isolated native task executor. Cannot authorize or publish database results."""

import sys
from pathlib import Path

from pydantic import ValidationError

from fea_backend.domain.advanced_tasks import AdvancedTaskContext
from fea_backend.domain.execution import ChildOutcome
from fea_backend.domain.serialization import contract_hash
from fea_backend.solvers.native.advanced3d.unilateral import AxialNumericalError
from fea_backend.errors import BackendError, DirectNumericalError, MaterialStaticNumericalError
from fea_backend.solvers.native.advanced3d.pdelta import PDeltaNonconvergence, PDeltaInstability

CONTEXT_BYTES = 16777216


def solve(context: AdvancedTaskContext, directory: Path) -> None:
    import numpy as np

    from fea_backend.solvers.native.advanced3d.common import check_cancel, source_hash
    from fea_backend.solvers.native.advanced3d.history_api import run_saved_modal_history
    from fea_backend.solvers.native.advanced3d.nonlinear import direct_history
    from fea_backend.solvers.native.advanced3d.pdelta import solve_pdelta
    from fea_backend.solvers.native.advanced3d.unilateral import solve_unilateral
    from fea_backend.workers.child import OutputWriter, phase

    cancel = lambda: (directory / "cancel.signal").exists()
    check_cancel(cancel)
    if source_hash() != context.runtime_source_hash:
        raise BackendError("RUNTIME_SOURCE_CHANGED", "Advanced task implementation differs")
    phase(directory, "solving")
    task = context.task
    if task.kind == "direct_history" and task.production_source is not None and context.limits.output_bytes <= 4198400:
        raise BackendError("OUTPUT_LIMIT", "Direct indexed packaging requires room for its summary")
    if task.kind == "static_path" and task.production_source is not None and context.limits.output_bytes <= 4198400:
        raise BackendError("OUTPUT_LIMIT", "Material-static packaging requires room for its bounded summary")
    if task.kind == "modal_history" and task.durable_task_hash is not None and context.limits.output_bytes <= 4198400:
        raise BackendError("OUTPUT_LIMIT", "Indexed history requires room for its bounded directory")
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        if task.kind == "modal_history":
            result = run_saved_modal_history(
                task.model, task.frozen_modal, task.modal_raw, task.settings, cancelled=cancel,
            )
        elif task.kind == "p_delta":
            from fea_backend.domain.pdelta_task import PDeltaReceipt
            from fea_backend.postprocessing.pdelta_quality import verify_pdelta
            solved = solve_pdelta(task.model, task.settings, cancelled=cancel)
            quality = verify_pdelta(task.model, task.settings, solved, cancelled=cancel)
            result = PDeltaReceipt(compiled_hash=task.model.compiled_hash,
                runtime_source_hash=context.runtime_source_hash, settings=task.settings,
                dof_keys=tuple((e.node_id, e.dof) for e in task.model.dof_map.entries),
                results=solved, quality=quality).model_dump(mode="json")
        elif task.kind == "static_path":
            from fea_backend.solvers.native.advanced3d.material_static_api import run_material_static
            static_receipt = run_material_static(task.model, task.settings, cancelled=cancel)
            result = static_receipt.model_dump(mode="json") if task.production_source is None else {}
        elif task.kind == "direct_history":
            if task.definition is not None:
                from fea_backend.solvers.native.advanced3d.direct_history_api import run_direct_history
                direct_receipt = run_direct_history(task.model, task.settings, cancelled=cancel)
                result = direct_receipt.model_dump(mode="json") if task.production_source is None else {}
            else:
                result = direct_history(task.model, task.settings, cancelled=cancel)
        elif task.kind == "unilateral_canonical":
            from fea_backend.solvers.native.advanced3d.unilateral_canonical import run_canonical_unilateral
            result = run_canonical_unilateral(task.model, task.settings, cancelled=cancel).model_dump(mode="json")
        else:
            result = solve_unilateral(task.definition, cancelled=cancel)
    check_cancel(cancel)
    if source_hash() != context.runtime_source_hash:
        raise BackendError("RUNTIME_SOURCE_CHANGED", "Advanced task source changed")
    phase(directory, "postprocessing")
    receipt = dict(
        schema_version="fea-advanced-task-receipt/1",
        execution="isolated_numerical_api", qualification="unverified",
        context_hash=contract_hash(context), runtime_source_hash=context.runtime_source_hash,
        kind=task.kind, result=result,
    )
    if task.kind == "direct_history" and task.production_source is not None:
        from fea_backend.postprocessing.direct_index import write_direct_artifact
        def require_live_direct() -> None:
            check_cancel(cancel)
        summary = write_direct_artifact(task.production_source, direct_receipt, directory / "direct-history.json",
            context.limits.output_bytes - 4194304, require_live_direct, task.model)
        receipt["result"] = summary.model_dump(mode="json")
        OutputWriter(context.limits.output_bytes - summary.index.artifact_bytes - 4096).json(directory / "advanced.json", receipt)
    elif task.kind == "static_path" and task.production_source is not None:
        from fea_backend.domain.material_static_task import MaterialStaticArtifact, MaterialStaticSummary
        bundle = MaterialStaticArtifact(source=task.production_source, receipt=static_receipt)
        writer = OutputWriter(context.limits.output_bytes - 4194304)
        checksum = writer.json(directory / "material-static.json", bundle.model_dump(mode="json"))
        summary = MaterialStaticSummary(source=task.production_source, artifact_checksum=checksum,
            artifact_bytes=writer.total, receipt_hash=contract_hash(static_receipt),
            dependency_hash=static_receipt.raw.dependency_hash, quality=static_receipt.quality,
            sample_count=len(static_receipt.raw.samples), iteration_count=len(static_receipt.raw.iterations),
            dof_count=len(static_receipt.dof_keys))
        receipt["result"] = summary.model_dump(mode="json")
        OutputWriter(context.limits.output_bytes - writer.total - 4096).json(directory / "advanced.json", receipt)
    elif task.kind == "modal_history" and task.durable_task_hash is not None:
        from fea_backend.postprocessing.history_index import write_history_artifact
        receipt["task_hash"] = task.durable_task_hash
        def require_live() -> None:
            check_cancel(cancel)
        index, compact = write_history_artifact(receipt, directory / "history.json",
            context.limits.output_bytes - 4194304, require_live)
        # OS output monitor counts both files; reserve an additional outcome allowance.
        OutputWriter(context.limits.output_bytes - index.artifact_bytes - 4096).json(
            directory / "advanced.json", {**compact, "history_index": index.model_dump(mode="json")})
    else:
        OutputWriter(context.limits.output_bytes).json(directory / "advanced.json", receipt)
    if source_hash() != context.runtime_source_hash:
        raise BackendError("RUNTIME_SOURCE_CHANGED", "Source changed during result packaging")


def main() -> int:
    from fea_backend.workers.runner.numerical import read_small

    directory = Path.cwd()
    try:
        if len(sys.argv) != 2:
            raise BackendError("INPUT_INVALID", "Exactly one private context required")
        context = AdvancedTaskContext.model_validate_json(read_small(Path(sys.argv[1]), CONTEXT_BYTES))
        solve(context, directory)
        outcome = ChildOutcome(status="completed")
    except (PDeltaNonconvergence, PDeltaInstability) as exc:
        from fea_backend.domain.pdelta_diagnostics import PDeltaFailureReport, PDeltaStepDiagnostic
        from fea_backend.solvers.native.advanced3d.common import source_hash
        from fea_backend.workers.child import OutputWriter
        if (context.task.kind == "p_delta" and context.task.production_source is not None
                and source_hash() == context.runtime_source_hash):
            source = context.task.production_source
            if isinstance(exc, PDeltaInstability):
                diagnostic = exc.diagnostic
            else:
                step = exc.history[-1].step
                diagnostic = PDeltaStepDiagnostic(case_id=exc.case_id, failed_step=step,
                    last_converged_step=step - 1, iterations=tuple(r for r in exc.history if r.step == step))
            report = PDeltaFailureReport(context_hash=contract_hash(context), task_hash=contract_hash(source),
                revision_id=source.revision_id, compiled_hash=source.compiled_hash,
                runtime_source_hash=context.runtime_source_hash,
                diagnostic=diagnostic)
            OutputWriter(min(65536, context.limits.output_bytes - 1024)).json(
                directory / "pdelta-failure.json", report.model_dump(mode="json"))
        outcome = ChildOutcome(status="failed", error_code=exc.code)
    except AxialNumericalError as exc:
        from fea_backend.domain.axial_diagnostics import AxialFailureReport
        from fea_backend.solvers.native.advanced3d.common import source_hash
        from fea_backend.workers.child import OutputWriter
        if (context.task.kind == "unilateral_canonical" and context.task.production_source is not None
                and source_hash() == context.runtime_source_hash):
            source = context.task.production_source
            report = AxialFailureReport(context_hash=contract_hash(context), task_hash=contract_hash(source),
                revision_id=source.revision_id, compiled_hash=source.compiled_hash,
                runtime_source_hash=context.runtime_source_hash, diagnostic=exc.diagnostic)
            OutputWriter(min(65536, context.limits.output_bytes - 1024)).json(
                directory / "axial-failure.json", report.model_dump(mode="json"))
        outcome = ChildOutcome(status="failed", error_code=exc.code)
    except MaterialStaticNumericalError as exc:
        from fea_backend.domain.material_static_diagnostics import MaterialStaticFailureReport
        from fea_backend.solvers.native.advanced3d.common import source_hash
        from fea_backend.workers.child import OutputWriter
        if (context.task.kind == "static_path" and context.task.production_source is not None
                and source_hash() == context.runtime_source_hash):
            source = context.task.production_source
            report = MaterialStaticFailureReport(context_hash=contract_hash(context), task_hash=contract_hash(source),
                revision_id=source.revision_id, compiled_hash=source.compiled_hash,
                runtime_source_hash=context.runtime_source_hash, diagnostic=exc.diagnostic)
            OutputWriter(min(65536, context.limits.output_bytes-1024)).json(
                directory / "material-static-failure.json", report.model_dump(mode="json"))
        outcome = ChildOutcome(status="failed", error_code=exc.code)
    except DirectNumericalError as exc:
        from fea_backend.domain.direct_diagnostics import DirectFailureReport
        from fea_backend.solvers.native.advanced3d.common import source_hash
        from fea_backend.workers.child import OutputWriter
        if (context.task.kind == "direct_history" and context.task.production_source is not None
                and source_hash() == context.runtime_source_hash):
            source = context.task.production_source
            report = DirectFailureReport(context_hash=contract_hash(context), task_hash=contract_hash(source),
                revision_id=source.revision_id, compiled_hash=source.compiled_hash,
                runtime_source_hash=context.runtime_source_hash, diagnostic=exc.diagnostic)
            OutputWriter(65536).json(directory / "direct-failure.json", report.model_dump(mode="json"))
        outcome = ChildOutcome(status="failed", error_code=exc.code)
    except BackendError as exc:
        outcome = ChildOutcome(status="failed", error_code=exc.code)
    except ValidationError:
        outcome = ChildOutcome(status="failed", error_code="INPUT_INVALID")
    except MemoryError:
        outcome = ChildOutcome(status="failed", error_code="OUT_OF_MEMORY")
    except Exception:
        outcome = ChildOutcome(status="failed", error_code="CHILD_INTERNAL_ERROR")
    (directory / "outcome.json").write_text(outcome.model_dump_json(), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
