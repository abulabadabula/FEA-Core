"""Bounded native-2d execution; SDK and credentials stay in the parent function."""

import asyncio
import hashlib
import re
import subprocess
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from time import perf_counter
from typing import TYPE_CHECKING, Annotated, Any
from uuid import UUID

from pydantic import Field, ValidationError, model_validator

from fea_backend.config import Settings
from fea_backend.domain.advanced_tasks import AdvancedTaskContext, PDeltaTask
from fea_backend.domain.execution import (
    AnyResultHeader,
    ProcessMeasurements,
    ProgressEvent,
    SolveContext,
)
from fea_backend.domain.models import Contract
from fea_backend.domain.timing import OutputTransfer
from fea_backend.errors import BackendError
from fea_backend.workers.cloud import sandbox_runner
from fea_backend.workers.cloud.artifact import runtime_wheel
from fea_backend.workers.cloud.policy import (
    CLOUD_ENGINES,
    MAX_DOFS,
    STATIC_ENGINES,
    bounded_modal,
    bounded_model,
    bounded_pdelta,
    require_cloud_pdelta,
    require_cloud_execution,
)
from fea_backend.workers.runner.advanced import validate_advanced_output
from fea_backend.workers.runner.numerical import validate_output

if TYPE_CHECKING:
    from vercel.sandbox import SandboxRuntimeSession

ROOT = str(sandbox_runner.ROOT)
MAX_BYTES = 1048576


Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class OutputFile(Contract):
    name: str
    size: Annotated[int, Field(strict=True, ge=0, le=MAX_BYTES)]
    sha256: Sha256


class Receipt(Contract):
    measurements: ProcessMeasurements
    files: Annotated[tuple[OutputFile, ...], Field(max_length=6)]
    archive_sha256: Sha256 | None

    @model_validator(mode="after")
    def bounded_files(self) -> "Receipt":
        if (
            self.measurements.isolation != "vercel-sandbox-linux/1"
            or (self.archive_sha256 is None) != (self.measurements.error_code is not None)
            or (self.archive_sha256 is None and self.files)
            or any(item.name not in sandbox_runner.FILES | sandbox_runner.PDELTA_FILES for item in self.files)
            or len({item.name for item in self.files}) != len(self.files)
            or sum(item.size for item in self.files) != self.measurements.output_bytes
        ):
            raise ValueError("Invalid Sandbox output receipt")
        return self


def bounded_context(context: SolveContext) -> bytes:
    limits = context.limits
    bounded_model(context.model)
    execution = context.plan.execution
    modal = context.plan.request.kind == "modal"
    if modal:
        frozen = execution.modal if execution else None
        bounded_modal(context.model, frozen.analysis if frozen else None)
        if (
            execution is None
            or frozen is None
            or context.plan.solver.engine != "native-modal-3d"
            or execution.settings.modal != frozen.analysis
            or execution.settings.postprocessing is not None
            or execution.settings.solver_options
            or set(context.plan.request.output_fields) != {"modal_summary", "modal_shape"}
            or context.plan.request.case_ids != (frozen.analysis.case_id,)
        ):
            raise BackendError("CLOUD_PLAN_UNSUPPORTED", "Complete bounded modal mapping required")
    dofs = 300 if context.model.dimension == 2 and not modal else MAX_DOFS
    if context.mesh is not None:
        if context.mesh.generation is not None:
            bounded_model(context.mesh.generation.generated_model)
        if (
            len(context.mesh.dof_map.entries) > dofs
            or context.mesh.settings.max_nodes > 1000
            or context.mesh.settings.max_elements > 2000
        ):
            raise BackendError("CLOUD_MODEL_LIMIT", "Frozen mesh exceeds free static limits")
    if (
        context.plan.solver.engine not in CLOUD_ENGINES
        or (not modal and context.plan.solver.engine not in STATIC_ENGINES)
        or (
            not modal
            and (context.model.dimension == 2) != (context.plan.solver.engine == "native-2d")
        )
        or context.plan.request.kind not in ("linear_static", "modal")
        or len(context.plan.request.case_ids) != 1
        or execution is None
        or execution.budgets.max_dofs > dofs
        or (not modal and context.model.dimension == 2 and len(context.model.nodes) * 3 > 300)
        or limits.wall_seconds > 30
        or limits.cpu_seconds > 30
        or limits.memory_mib > 512
        or limits.output_bytes > MAX_BYTES
        or limits.log_bytes > 65536
        or limits.blas_threads != 1
    ):
        raise BackendError("CLOUD_PLAN_UNSUPPORTED", "Plan exceeds accepted Sandbox limits")
    data = context.model_dump_json().encode()
    if len(data) > MAX_BYTES:
        raise BackendError("SOLVE_CONTEXT_INVALID", "Cloud solve context exceeds 1 MiB")
    return data


async def read_bounded(session: "SandboxRuntimeSession", name: str, maximum: int) -> bytes:
    async with session.fs.open(name, "rb") as stream:
        value = await stream.read(maximum + 1)
    if len(value) > maximum:
        raise BackendError("OUTPUT_LIMIT", "Sandbox file exceeds declared size")
    return value


async def download(
    session: "SandboxRuntimeSession", context: SolveContext | AdvancedTaskContext, directory: Path
) -> ProcessMeasurements:
    started = perf_counter()
    receipt_data = await read_bounded(session, ROOT + "/receipt.json", 8192)
    transfers = [OutputTransfer(
        name="receipt.json", bytes_read=len(receipt_data),
        elapsed_ms=(perf_counter() - started) * 1000,
    )]
    try:
        receipt = Receipt.model_validate_json(receipt_data)
    except ValidationError:
        raise BackendError("OUTPUT_INVALID", "Invalid Sandbox receipt") from None
    allowed = sandbox_runner.PDELTA_FILES if isinstance(context, AdvancedTaskContext) else sandbox_runner.FILES
    if any(item.name not in allowed for item in receipt.files):
        raise BackendError("OUTPUT_INVALID", "Sandbox output does not belong to this task")
    measured, limits = receipt.measurements, context.limits
    if measured.error_code is not None:
        raise BackendError(measured.error_code, "Sandbox numerical process stopped")
    if (
        measured.exit_code != 0
        or measured.output_bytes > limits.output_bytes
        or measured.log_bytes > limits.log_bytes
        or measured.peak_memory_bytes > limits.memory_mib * 1048576
        or measured.cpu_ms > limits.cpu_seconds * 1000
    ):
        raise BackendError("OUTPUT_INVALID", "Sandbox measurements exceed frozen limits")
    started = perf_counter()
    archive = await read_bounded(
        session, ROOT + "/" + sandbox_runner.OUTPUT_ARCHIVE, measured.output_bytes
    )
    transfers.append(OutputTransfer(
        name=sandbox_runner.OUTPUT_ARCHIVE, bytes_read=len(archive),
        elapsed_ms=(perf_counter() - started) * 1000,
    ))
    if (
        len(archive) != measured.output_bytes
        or hashlib.sha256(archive).hexdigest() != receipt.archive_sha256
    ):
        raise BackendError("RESULT_INTEGRITY_INVALID", "Sandbox archive checksum differs")

    offset = 0
    verified = {}
    for item in receipt.files:
        member = memoryview(archive)[offset:offset + item.size]
        if hashlib.sha256(member).hexdigest() != item.sha256:
            raise BackendError("RESULT_INTEGRITY_INVALID", "Sandbox output checksum differs")
        verified[item.name] = member
        offset += item.size
    for name, member in verified.items():
        (directory / name).write_bytes(member)
    return measured.model_copy(update={"output_transfers": tuple(transfers)})


class SandboxExecutor:
    def __init__(
        self,
        snapshot_id: str,
        *,
        settings: Settings | None = None,
        reserve: Callable[[UUID, str], None] | None = None,
    ) -> None:
        if not re.fullmatch(r"snap_[A-Za-z0-9]+", snapshot_id):
            raise ValueError("An immutable Sandbox snapshot ID is required")
        self.snapshot_id = snapshot_id
        self.settings, self.reserve = settings, reserve
        self.cleanup_confirmed = True
        self.timings: dict[str, float] = {}

    def __call__(
        self,
        context: SolveContext,
        directory: Path,
        cancel: Callable[[], bool] = lambda: False,
        progress: Callable[[ProgressEvent], None] = lambda _: None,
    ) -> tuple[AnyResultHeader, ProcessMeasurements]:
        require_cloud_execution(self.settings)
        self.timings = {}
        data = bounded_context(context)
        if cancel():
            raise BackendError("CANCELLED", "Attempt cancelled before Sandbox creation")
        directory.mkdir(parents=False, exist_ok=False)
        output = directory / "output"
        output.mkdir()
        measurements = asyncio.run(self._run(context, data, output, cancel, progress))
        if cancel():
            raise BackendError("CANCELLED", "Attempt cancelled before result validation")
        started = perf_counter()
        header = validate_output(context, output)
        self.timings["output_validation"] = (perf_counter() - started) * 1000
        return header, measurements.model_copy(update={
            "timings_ms": {**measurements.timings_ms, **self.timings}
        })

    def pdelta(
        self,
        context: AdvancedTaskContext,
        directory: Path,
        cancel: Callable[[], bool],
        attempt_id: UUID,
    ) -> tuple[dict[str, Any], ProcessMeasurements]:
        require_cloud_pdelta(self.settings)
        self.timings = {}
        context = AdvancedTaskContext.model_validate(context.model_dump(mode="json"))
        task, limits = context.task, context.limits
        if not isinstance(task, PDeltaTask) or task.production_source is None:
            raise BackendError("CLOUD_PLAN_UNSUPPORTED", "Frozen P-Delta task required")
        bounded_pdelta(task.settings, limits.wall_seconds, limits.memory_mib)
        if (
            len(task.model.nodes) > 1000 or len(task.model.elements) > 2000
            or len(task.model.dof_map.entries) > MAX_DOFS
            or limits.cpu_seconds > 30 or limits.output_bytes > MAX_BYTES
            or limits.log_bytes > 65536 or limits.blas_threads != 1
        ):
            raise BackendError("CLOUD_PLAN_UNSUPPORTED", "P-Delta exceeds Sandbox limits")
        data = context.model_dump_json().encode()
        if len(data) > MAX_BYTES:
            raise BackendError("SOLVE_CONTEXT_INVALID", "Cloud solve context exceeds 1 MiB")
        if cancel():
            raise BackendError("CANCELLED", "Attempt cancelled before Sandbox creation")
        directory.mkdir(parents=False, exist_ok=False)
        output = directory / "output"
        output.mkdir()
        measurements = asyncio.run(self._run(
            context, data, output, cancel, lambda _: None, attempt_id=attempt_id
        ))
        result, measurements = validate_advanced_output(context, output, measurements, cancel)
        return result, measurements.model_copy(update={
            "timings_ms": {**measurements.timings_ms, **self.timings}
        })

    async def _run(
        self,
        context: SolveContext | AdvancedTaskContext,
        data: bytes,
        output: Path,
        cancel: Callable[[], bool],
        progress: Callable[[ProgressEvent], None],
        *,
        attempt_id: UUID | None = None,
    ) -> ProcessMeasurements:
        require_cloud_execution(self.settings)
        if isinstance(context, SolveContext):
            attempt_id = context.attempt_id
            child_args = []
        else:
            child_args = ["p_delta"]
        if attempt_id is None:
            raise BackendError("CLOUD_ALLOCATION_DENIED", "Durable attempt required")
        wheel, wheel_sha256 = runtime_wheel(self.snapshot_id)
        if self.reserve is None:
            raise BackendError("CLOUD_ALLOCATION_DENIED", "Durable attempt reservation required")
        # A rejected/unknown repeated reservation must not release an earlier orphan hold.
        self.cleanup_confirmed = False
        self.reserve(attempt_id, self.snapshot_id)
        # Lazy imports preserve the Windows install and its existing SDK-free path.
        import anyio
        from vercel import sandbox
        from vercel.api import session
        from vercel.sandbox import (
            NetworkPolicy,
            SandboxError,
            SandboxResources,
            SandboxServiceOptions,
            SnapshotSource,
        )

        box = None
        try:
            options = SandboxServiceOptions(
                request_timeout=timedelta(seconds=5), file_transfer_timeout=timedelta(seconds=5)
            )
            async with session(service_options=[options]):
                try:
                    # VM timeout is independent of this function and its lease heartbeat.
                    with anyio.fail_after(90):
                        # An interrupted create may have succeeded remotely.
                        self.cleanup_confirmed = False
                        started = perf_counter()
                        box = await sandbox.create_sandbox(
                            name="fea-core-attempt-" + attempt_id.hex,
                            source=SnapshotSource(snapshot_id=self.snapshot_id),
                            resources=SandboxResources(vcpus=1, memory=2048),
                            execution_time_limit=75,
                            persistent=False,
                            ports=[],
                            network_policy=NetworkPolicy.deny_all(),
                            region="hnd1",
                        )
                        # Bind to the created session to avoid an unconditional resume request.
                        # Older creation responses may omit the attached session.
                        runtime = box.current_session or await box.session()
                        self.timings["sandbox_start"] = (perf_counter() - started) * 1000
                        if cancel():
                            raise BackendError("CANCELLED", "Attempt cancelled during VM startup")
                        started = perf_counter()
                        async with runtime.fs.batch(cwd=str(sandbox_runner.WORKSPACE)) as batch:
                            batch.write_bytes(sandbox_runner.CONTEXT_FILE, data, mode=0o600)
                            batch.write_bytes(sandbox_runner.RUNTIME_FILE, wheel, mode=0o600)
                            batch.write_bytes(
                                sandbox_runner.RUNNER_FILE,
                                Path(sandbox_runner.__file__).read_bytes(),
                                mode=0o600,
                            )
                        self.timings["input_upload"] = (perf_counter() - started) * 1000
                        started = perf_counter()
                        command = await runtime.create_command(
                            sandbox_runner.PYTHON,
                            ["-I", sandbox_runner.RUNNER_FILE, wheel_sha256, *child_args],
                            cwd=str(sandbox_runner.WORKSPACE),
                            kill_after=40,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                        progress(ProgressEvent(phase="solving"))
                        waiter = asyncio.create_task(command.wait())
                        try:
                            while not waiter.done():
                                if cancel():
                                    raise BackendError(
                                        "CANCELLED", "Attempt cancelled during solve"
                                    )
                                await anyio.sleep(0.25)
                            returncode = await waiter
                        finally:
                            waiter.cancel()
                            await asyncio.gather(waiter, return_exceptions=True)
                        if returncode != 0:
                            raise BackendError("PROCESS_CRASH", "Sandbox supervisor failed")
                        self.timings["sandbox_command"] = (perf_counter() - started) * 1000
                        started = perf_counter()
                        measured = await download(runtime, context, output)
                        self.timings["output_download"] = (perf_counter() - started) * 1000
                        return measured
                finally:
                    if box is not None:
                        # Destroy the attempt, retaining the reusable source snapshot.
                        with anyio.CancelScope(shield=True), anyio.fail_after(20):
                            started = perf_counter()
                            await box.destroy(delete_orphan_snapshots=False)
                            self.timings["sandbox_cleanup"] = (perf_counter() - started) * 1000
                            self.cleanup_confirmed = True
        except BackendError:
            raise
        except TimeoutError:
            raise BackendError("WALL_TIME_LIMIT", "Sandbox operation exceeded deadline") from None
        except SandboxError:
            # SDK response bodies may include provider metadata or credentials.
            raise BackendError("NETWORK_FAILURE", "Sandbox service unavailable") from None
