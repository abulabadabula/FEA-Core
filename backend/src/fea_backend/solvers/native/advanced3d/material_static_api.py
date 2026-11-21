"""Checked fixed-geometry material static execution using existing assembly/constitutive kernels."""

from typing import Any

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.inelastic3d import StaticPathSettings
from fea_backend.domain.material_static import MaterialStaticRaw, MaterialStaticReceipt
from fea_backend.errors import BackendError
from fea_backend.postprocessing.material_static import verify_material_static
from fea_backend.solvers.native.advanced3d.common import check_cancel, source_hash
from fea_backend.solvers.native.advanced3d.nonlinear import static_path


def run_material_static(model: AnalysisModel, settings: StaticPathSettings,
                        *, cancelled: Any = None) -> MaterialStaticReceipt:
    settings = StaticPathSettings.model_validate(settings.model_dump(mode="json"))
    runtime = source_hash()
    check_cancel(cancelled)
    raw = MaterialStaticRaw.model_validate(static_path(model, settings, cancelled=cancelled))
    quality = verify_material_static(model, raw, cancelled=cancelled)
    if runtime != source_hash():
        raise BackendError("RUNTIME_SOURCE_CHANGED", "Source changed during material static execution")
    return MaterialStaticReceipt(revision_id=model.revision_id, compiled_hash=model.compiled_hash,
        runtime_source_hash=runtime, dof_keys=tuple((e.node_id, e.dof) for e in model.dof_map.entries),
        raw=raw, quality=quality)
