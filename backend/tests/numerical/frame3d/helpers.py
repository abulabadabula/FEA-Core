from uuid import UUID

from fea_backend.domain.compilation import CompileRequest, CompileSettings
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import content_hash
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.pynite_adapter.adapter import PyniteAdapter
from fea_backend.solvers.pynite_adapter.engine import solve
from fea_backend.solvers.pynite_adapter.verification import benchmark_model


def compiled(document, settings=None):
    canonical = CanonicalModel.model_validate(document)
    result = compile_model(
        canonical,
        CompileRequest(
            revision_id=UUID(int=10),
            revision_hash=content_hash(canonical),
            settings=settings or CompileSettings(),
        ),
    )
    assert result.model is not None, result.report.issues
    return result.model


def run(document, *, stations=11):
    model = compiled(document)
    assert not PyniteAdapter().validate(model, ())
    return solve(model, tuple(c.id for c in model.cases), stations=stations)


def split_document():
    value = benchmark_model()
    value["nodes"] += [
        dict(id="node:m", coordinates=[1.5, 0, 0]),
        dict(id="node:k", coordinates=[1.5, 0, 2]),
    ]
    value["elements"].append(
        dict(id="member:branch", kind="frame3d", node_ids=["node:m", "node:k"], section_id="sec:1")
    )
    value["supports"].append(
        dict(node_id="node:k", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"])
    )
    value["loads"] = [
        dict(
            id="udl:1",
            kind="uniform_frame",
            pattern_id="pattern:1",
            target_id="member:1",
            coordinate_system="global",
            value=[0, -500, 0],
        )
    ]
    return value
