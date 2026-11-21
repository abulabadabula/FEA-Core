"""Modal child serialization and parent validation, within existing process limits."""

import io
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from fea_backend.domain.contracts import AnalysisModel, ModalBundle, RawResult
from fea_backend.domain.execution import ModalResultHeader, SolveContext
from fea_backend.domain.modal import FrozenModalInput, ModalDof
from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal_context import modal_mass_evidence
from fea_backend.postprocessing.modal_inputs import contract_hash
from fea_backend.preprocessing.modal_geometry import build_modal_geometry

if TYPE_CHECKING:
    from fea_backend.workers.child import OutputWriter


def write_modal(
    bundle: ModalBundle,
    model: AnalysisModel,
    writer: "OutputWriter",
    directory: Path,
    raw_hash: str,
    frozen: FrozenModalInput,
) -> None:
    if bundle.normalization.raw_checksum != raw_hash:
        raise BackendError("RESULT_INTEGRITY_INVALID", "Modal raw serialization differs")
    shapes = np.asarray([m.shape for m in bundle.raw.result.modes], dtype="<f8")
    buffer = io.BytesIO()
    np.save(buffer, shapes, allow_pickle=False)
    data = buffer.getvalue()
    from fea_backend.domain.serialization import digest

    with (directory / "fields.bin").open("xb") as stream:
        writer.write(stream, data)
    geometry = build_modal_geometry(model, bundle.normalization.mesh)
    header = ModalResultHeader(
        mass_evidence=modal_mass_evidence(frozen, bundle.raw),
        geometry=geometry,
        geometry_checksum=geometry.checksum(),
        manifest=bundle.manifest,
        normalization=bundle.normalization,
        dofs=tuple(
            ModalDof(node_id=e.node_id, dof=e.dof, unit="1" if e.dof.startswith("U") else "1/m")
            for e in model.dof_map.entries
        ),
        field_rows=int(shapes.size),
        fields_checksum=digest(data),
        shape_data_offset=len(data) - int(shapes.nbytes),
        shape_header_checksum=digest(data[: len(data) - int(shapes.nbytes)]),
        mode_checksums=tuple(digest(row.tobytes()) for row in shapes),
    )
    writer.json(directory / "header.json", header.model_dump(mode="json"))


def validate_modal_output(
    context: SolveContext, directory: Path, header: ModalResultHeader
) -> ModalResultHeader:
    from fea_backend.workers.runner.numerical import hash_file, read_small

    plan, meta = context.plan, header.normalization
    execution = plan.execution
    if execution is None or execution.modal is None or plan.request.kind != "modal":
        raise BackendError(
            "RESULT_INTEGRITY_INVALID", "Modal result requires frozen modal execution"
        )
    frozen = execution.modal
    raw = RawResult.model_validate_json(
        read_small(directory / "raw.json", min(context.limits.output_bytes, 67108864))
    )
    if (
        raw.modal_data is None
        or raw.modal_data.result.method
        != (frozen.analysis.settings.method or "reciprocal_symmetric_dense/1")
        or raw.attempt_id != context.attempt_id
        or meta.revision_hash != plan.revision_hash
        or meta.plan_hash != plan.plan_hash
        or meta.compiled_hash != execution.compiled_hash
        or meta.mesh != execution.mesh
        or meta.implementation_hash != frozen.runtime_source_hash
        or meta.quality.input_hash != contract_hash(frozen)
        or meta.quality.runtime_source_hash != frozen.runtime_source_hash
        or meta.quality.reference_version != frozen.reference_version
        or meta.quality.raw_hash != contract_hash(raw.modal_data)
        or tuple((d.node_id, d.dof) for d in header.dofs) != frozen.dof_keys
        or header.geometry != frozen.geometry
        or header.mass_evidence != modal_mass_evidence(frozen, raw.modal_data)
        or meta.summary.mass_definition != frozen.analysis.mass
        or meta.summary.settings != frozen.analysis.settings
        or meta.summary.solver_diagnostics != raw.modal_data.result.solver_diagnostics
        or (meta.summary.solver_diagnostics.version if meta.summary.solver_diagnostics else None)
        != frozen.solver_diagnostics_version
        or (
            meta.summary.solver_diagnostics is not None
            and meta.summary.solver_diagnostics.eigenpair_elapsed_seconds
            > context.limits.wall_seconds
        )
        or meta.summary.case_id != frozen.analysis.case_id
        or meta.summary.direction_mass != raw.modal_data.result.direction_mass
        or header.manifest.raw_checksum != hash_file(directory / "raw.json")
        or header.fields_checksum != hash_file(directory / "fields.bin")
        or (
            header.manifest.result_id,
            header.manifest.revision_id,
            header.manifest.plan_id,
            header.manifest.attempt_id,
        )
        != (context.result_id, plan.revision_id, plan.plan_id, context.attempt_id)
        or (header.manifest.engine, header.manifest.engine_version, header.manifest.adapter_version)
        != (plan.solver.engine, plan.solver.engine_version, plan.solver.adapter_version)
    ):
        raise BackendError("RESULT_INTEGRITY_INVALID", "Modal child provenance differs")
    shapes = np.load(
        directory / "fields.bin", allow_pickle=False, mmap_mode="r", max_header_size=4096
    )
    try:
        expected = np.asarray([m.shape for m in raw.modal_data.result.modes], dtype="<f8")
        if (
            shapes.dtype != np.dtype("<f8")
            or shapes.shape != expected.shape
            or shapes.shape != (len(meta.summary.modes), len(header.dofs))
            or not np.isfinite(shapes).all()
            or not np.array_equal(shapes, expected)
        ):
            raise BackendError(
                "RESULT_INTEGRITY_INVALID", "Modal shape artifact differs from checked raw"
            )
        from fea_backend.domain.serialization import digest

        with (directory / "fields.bin").open("rb") as stream:
            prefix = stream.read(header.shape_data_offset)
        if (
            digest(prefix) != header.shape_header_checksum
            or tuple(digest(row.tobytes()) for row in shapes) != header.mode_checksums
        ):
            raise BackendError("RESULT_INTEGRITY_INVALID", "Modal shape directory checksums differ")
        from fea_backend.domain.modal import ModalModeSummary

        if (
            tuple(ModalModeSummary.from_mode(m) for m in raw.modal_data.result.modes)
            != meta.summary.modes
        ):
            raise BackendError("RESULT_INTEGRITY_INVALID", "Modal summary differs from checked raw")
    finally:
        del shapes
    return header
