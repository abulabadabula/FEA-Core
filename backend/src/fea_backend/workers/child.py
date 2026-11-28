"""Installed numerical entry point: pure JSON input, fixed output names, no DB access."""

import hashlib
import json
import os
import sys
from time import perf_counter
from pathlib import Path
from typing import IO

from pydantic import ValidationError

from fea_backend.domain.execution import ChildOutcome, ProgressEvent, ResultHeader, SolveContext
from fea_backend.errors import BackendError


class OutputWriter:
    """Shared byte budget across raw data, normalized rows and metadata."""

    def __init__(self, maximum: int) -> None:
        self.maximum, self.total = maximum, 0

    def write(self, stream: IO[bytes], data: bytes) -> None:
        if self.total + len(data) > self.maximum:
            raise BackendError("OUTPUT_LIMIT", "Numerical output exceeds frozen worker limit")
        stream.write(data)
        self.total += len(data)

    def json(self, path: Path, value: object) -> str:
        digest = hashlib.sha256()
        encoder = json.JSONEncoder(sort_keys=True, separators=(",", ":"), allow_nan=False)
        with path.open("xb") as stream:
            for chunk in encoder.iterencode(value):
                data = chunk.encode()
                self.write(stream, data)
                digest.update(data)
            stream.flush()
            os.fsync(stream.fileno())
        return "sha256:" + digest.hexdigest()


def phase(directory: Path, value: str) -> None:
    if (directory / "cancel.signal").exists():
        raise BackendError("CANCELLED", "Numerical execution cancelled")
    progress = ProgressEvent.model_validate({"phase": value})
    # Append-only avoids Windows rename-vs-open sharing races. There are only
    # seven phase records; the parent ignores an incomplete final line.
    with (directory / "progress.jsonl").open("ab") as stream:
        stream.write((progress.model_dump_json() + "\n").encode())


def solve(context: SolveContext, directory: Path, timings: dict[str, float] | None = None) -> None:
    timings = timings if timings is not None else {}
    previous = perf_counter()

    def stamp(stage: str) -> None:
        nonlocal previous
        now = perf_counter()
        timings[stage] = (now - previous) * 1000
        previous = now

    # Imports occur only inside the already constrained process. No vendor object
    # crosses this boundary, and engine/version/receipt are checked again here.
    from fea_backend.application.analysis_plans.planner import plan_hash, require_frozen_adapter
    from fea_backend.domain.compilation import CompileRequest
    from fea_backend.domain.contracts import ResultManifest
    from fea_backend.domain.serialization import content_hash
    from fea_backend.preprocessing.compiler import compile_model
    from fea_backend.solvers.registry import production_registry
    stamp("imports")

    plan = context.plan
    phase(directory, "validating")
    if plan_hash(plan) != plan.plan_hash or content_hash(context.model) != plan.revision_hash:
        raise BackendError("PLAN_INTEGRITY_INVALID", "Frozen input or plan checksum differs")
    assert plan.execution is not None
    analysis_model = context.model
    if plan.execution.mesh is not None:
        from fea_backend.preprocessing.mesh_execution import resolve_mesh

        if context.mesh is None:
            raise BackendError("MESH_INTEGRITY_INVALID", "Frozen mesh payload is missing")
        phase(directory, "meshing")
        analysis_model = resolve_mesh(
            context.model, plan.revision_id, plan.revision_hash, context.mesh, plan.execution.mesh
        )
    compiled = compile_model(
        analysis_model,
        CompileRequest(
            revision_id=plan.revision_id,
            revision_hash=plan.execution.mesh.analysis_model_hash
            if plan.execution.mesh is not None
            else plan.revision_hash,
            settings=plan.execution.settings.compiler,
        ),
    )
    if compiled.model is None:
        raise BackendError("COMPILATION_FAILED", "Frozen model cannot be compiled")
    stamp("validation_compile")
    registry = production_registry(
        (plan.solver.engine,), offline_receipt=os.environ.get("FEA_OFFLINE_VERIFICATION") == "1"
    )
    adapter = require_frozen_adapter(plan, compiled.model, registry).adapter
    stamp("engine_setup")
    phase(directory, "assembling")
    prepared = adapter.prepare(compiled.model, plan)
    stamp("assembly")
    phase(directory, "solving")
    raw = adapter.solve(prepared, context.attempt_id)
    stamp("solve")
    phase(directory, "postprocessing")
    writer = OutputWriter(context.limits.output_bytes)
    raw_hash = writer.json(directory / "raw.json", raw.model_dump(mode="json"))
    bundle = adapter.normalize_results(
        raw,
        ResultManifest(
            result_id=context.result_id,
            revision_id=plan.revision_id,
            plan_id=plan.plan_id,
            attempt_id=context.attempt_id,
            engine=plan.solver.engine,
            engine_version=plan.solver.engine_version,
            adapter_version=plan.solver.adapter_version,
            artifacts=(),
        ),
        model=compiled.model,
        plan=plan,
    )
    stamp("postprocessing")
    from fea_backend.domain.contracts import ModalBundle

    if isinstance(bundle, ModalBundle):
        from fea_backend.workers.modal import write_modal

        assert plan.execution is not None and plan.execution.modal is not None
        write_modal(bundle, compiled.model, writer, directory, raw_hash, plan.execution.modal)
        stamp("result_encoding")
        return
    if bundle.normalization is None or raw_hash != bundle.manifest.raw_checksum:
        raise BackendError("RESULT_INTEGRITY_INVALID", "Raw provenance differs")
    from fea_backend.application.result_queries.codec import write_pack
    from fea_backend.domain.result_layouts import FieldBlockIndex

    field_index, field_hash, field_count = write_pack(
        directory / "fields.bin",
        bundle.fields,
        FieldBlockIndex(
            result_id=context.result_id,
            revision_id=plan.revision_id,
            plan_id=plan.plan_id,
            attempt_id=context.attempt_id,
            compiled_hash=compiled.model.compiled_hash,
            mesh_hash=plan.execution.mesh.mesh_hash if plan.execution.mesh else None,
            row_count=0,
            blocks=(),
        ),
        writer.write,
    )
    header = ResultHeader(
        fields_encoding="fea-indexed-npy/1",
        fields_index=field_index,
        manifest=bundle.manifest,
        quality=bundle.quality,
        issues=bundle.issues,
        normalization=bundle.normalization,
        field_rows=field_count,
        fields_checksum=field_hash,
    )
    writer.json(directory / "header.json", header.model_dump(mode="json"))
    stamp("result_encoding")
    if bundle.quality == "failed":
        raise BackendError("RESULT_QUALITY_FAILED", "Numerical quality gate failed")


def main() -> int:
    directory = Path.cwd()
    started = perf_counter()
    timings: dict[str, float] = {}
    try:
        if len(sys.argv) != 2:
            raise BackendError("SOLVE_CONTEXT_INVALID", "Exactly one context file required")
        with Path(sys.argv[1]).open("rb") as stream:
            data = stream.read(16_777_217)
        if len(data) > 16_777_216:
            raise BackendError("SOLVE_CONTEXT_INVALID", "Solve context exceeds size limit")
        context = SolveContext.model_validate_json(data)
        phase(directory, "loading")
        timings["input_decode"] = (perf_counter() - started) * 1000
        solve(context, directory, timings)
        outcome = ChildOutcome(status="completed")
    except MemoryError:
        outcome = ChildOutcome(status="failed", error_code="OUT_OF_MEMORY")
    except BackendError as exc:
        outcome = ChildOutcome(status="failed", error_code=exc.code)
    except ValidationError:
        outcome = ChildOutcome(status="failed", error_code="SOLVE_CONTEXT_INVALID")
    except Exception:
        # No traceback/raw input/secrets written to stdout or outcome.
        outcome = ChildOutcome(status="failed", error_code="CHILD_INTERNAL_ERROR")
    timings["child_total"] = (perf_counter() - started) * 1000
    outcome = outcome.model_copy(update={"timings_ms": timings})
    (directory / "outcome.json").write_text(outcome.model_dump_json(), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
