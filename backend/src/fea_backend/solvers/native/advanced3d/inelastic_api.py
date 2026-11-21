"""Versioned local JSON API for histories, end hinges, layered shells and pushover."""

import argparse
import json
from pathlib import Path
from typing import Any
from uuid import UUID

import numpy as np
from pydantic import ValidationError

from fea_backend.domain.compilation import CompileRequest, CompileSettings
from fea_backend.domain.inelastic3d import InelasticRequest
from fea_backend.domain.models import CanonicalModel, Contract
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.advanced3d.common import dependency, source_hash
from fea_backend.solvers.native.advanced3d.nonlinear import direct_history, static_path
from fea_backend.solvers.native.advanced3d.time_history import modal_history
from fea_backend.solvers.native.advanced3d.unilateral_canonical import run_canonical_unilateral


class InelasticDocument(Contract):
    model: CanonicalModel
    revision_id: UUID
    compiler: CompileSettings
    analysis: InelasticRequest


def analyze(document: InelasticDocument, *, cancelled: Any = None) -> dict[str, Any]:
    runtime = source_hash()
    compiled = compile_model(
        document.model,
        CompileRequest(
            revision_id=document.revision_id,
            revision_hash=content_hash(document.model),
            settings=document.compiler,
        ),
    )
    if compiled.model is None:
        raise BackendError("INELASTIC_COMPILATION_FAILED", str(compiled.report.issues))
    model, request = compiled.model, document.analysis
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            results = (
                [modal_history(model, s, cancelled=cancelled) for s in request.modal_histories]
                + [static_path(model, s, cancelled=cancelled) for s in request.static_paths]
                + [direct_history(model, s, cancelled=cancelled) for s in request.direct_histories]
                + [run_canonical_unilateral(model, s, cancelled=cancelled).model_dump(mode="json")
                   for s in request.unilateral_statics]
            )
    except (FloatingPointError, OverflowError, np.linalg.LinAlgError) as exc:
        raise BackendError(
            "NONLINEAR_NUMERICAL_FAILURE", "Nonfinite arithmetic or failed factorization"
        ) from exc
    if runtime != source_hash():
        raise BackendError("RUNTIME_SOURCE_CHANGED", "Source changed during numerical execution")
    return dict(
        schema_version="fea-native-inelastic3d/1",
        execution="local_numerical_api",
        runtime_source_hash=runtime,
        input_hash=dependency(model, request, runtime),
        dof_keys=[[e.node_id, e.dof] for e in model.dof_map.entries],
        results=results,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Local native histories and material nonlinearity")
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or args.input.resolve() == args.output.resolve():
        parser.error("Output must be a new file")
    try:
        result = analyze(InelasticDocument.model_validate_json(args.input.read_bytes()))
        encoded = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2)
    except (BackendError, ValidationError) as exc:
        print(
            json.dumps(
                exc.as_dict()
                if isinstance(exc, BackendError)
                else {"code": "INPUT_INVALID", "message": str(exc)}
            )
        )
        return 2
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(encoded + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
