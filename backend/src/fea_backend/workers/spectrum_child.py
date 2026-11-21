"""Data-only spectrum child; existing process monitor supplies OS isolation."""

import sys
from pathlib import Path
from typing import Self

from pydantic import ValidationError, model_validator

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.execution import ChildOutcome, ProcessLimits
from fea_backend.domain.modal import ModalRawResult
from fea_backend.domain.models import Contract
from fea_backend.domain.serialization import contract_hash
from fea_backend.domain.spectrum import FrozenSpectrumInput
from fea_backend.errors import BackendError

CONTEXT_BYTES = 16_777_216


class SpectrumSolveContext(Contract):
    model: AnalysisModel
    frozen: FrozenSpectrumInput
    modal_raw: ModalRawResult
    limits: ProcessLimits

    @model_validator(mode="after")
    def bounded_dependency(self) -> Self:
        if (
            self.limits.wall_seconds > 120
            or self.limits.cpu_seconds > self.limits.wall_seconds
            or self.limits.memory_mib > 2048
            or self.limits.output_bytes > 67_108_864
            or self.frozen.modal_raw_hash != contract_hash(self.modal_raw)
            or self.modal_raw.input_hash != contract_hash(self.frozen.modal)
            or self.model.revision_id != self.frozen.modal.revision_id
            or self.model.compiled_hash != self.frozen.modal.compiled_hash
        ):
            raise ValueError("SPECTRUM_CONTEXT_INVALID")
        return self


def solve(context: SpectrumSolveContext, directory: Path) -> None:
    from fea_backend.solvers.native.advanced3d.spectrum_api import run_verified_spectrum
    from fea_backend.workers.child import OutputWriter, phase

    phase(directory, "validating")
    checked = run_verified_spectrum(
        context.model,
        context.frozen,
        context.modal_raw,
        cancelled=lambda: (directory / "cancel.signal").exists(),
    )
    phase(directory, "postprocessing")
    OutputWriter(context.limits.output_bytes).json(
        directory / "spectrum.json", checked.model_dump(mode="json")
    )
    phase(directory, "publishing")  # readiness only; child cannot publish to DB


def main() -> int:
    directory = Path.cwd()
    try:
        from fea_backend.workers.runner.numerical import read_small

        if len(sys.argv) != 2:
            raise BackendError("SPECTRUM_CONTEXT_INVALID", "Exactly one private context required")
        context = SpectrumSolveContext.model_validate_json(
            read_small(Path(sys.argv[1]), CONTEXT_BYTES)
        )
        solve(context, directory)
        outcome = ChildOutcome(status="completed")
    except BackendError as exc:
        outcome = ChildOutcome(status="failed", error_code=exc.code)
    except ValidationError:
        outcome = ChildOutcome(status="failed", error_code="SPECTRUM_CONTEXT_INVALID")
    except MemoryError:
        outcome = ChildOutcome(status="failed", error_code="OUT_OF_MEMORY")
    except Exception:
        outcome = ChildOutcome(status="failed", error_code="CHILD_INTERNAL_ERROR")
    (directory / "outcome.json").write_text(outcome.model_dump_json(), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
