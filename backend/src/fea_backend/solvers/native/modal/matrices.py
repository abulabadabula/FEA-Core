"""Original physical stiffness; planar models retain their actual XY/RZ DOFs."""

import json
from typing import Any

from fea_backend.domain.compilation import CompiledCase
from fea_backend.domain.contracts import AnalysisModel


def is_planar(model: AnalysisModel) -> bool:
    return bool(json.loads(model.canonical_snapshot)["model"]["dimension"] == 2)


def stiffness(model: AnalysisModel) -> Any:
    # Assemble no static load RHS. This internal zero-load column is never a
    # source case, plan, task or result; pure modal models need no static cases.
    physical = model.model_copy(
        update={
            "cases": (CompiledCase(id="modal:stiffness-only", kind="linear_static"),),
            "loads": (),
        }
    )
    if is_planar(model):
        from fea_backend.solvers.native.kernel import assemble_system

        return assemble_system(physical).stiffness
    from fea_backend.solvers.native.shell.kernel import assemble

    return assemble(physical, None, False)[0]
