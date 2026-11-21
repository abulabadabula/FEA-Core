"""python -m fea_backend.solvers.native.advanced3d INPUT.json OUTPUT.json"""

import argparse
import json
from pathlib import Path

from pydantic import ValidationError

from fea_backend.domain.advanced3d import AdvancedDocument
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.api import analyze
from fea_backend.solvers.native.advanced3d.pdelta import PDeltaNonconvergence


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Local native 3D modal/spectrum/P-Delta numerical API"
    )
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.input.resolve() == args.output.resolve() or args.output.exists():
        parser.error("Output must be a new file, different from the input")
    try:
        document = AdvancedDocument.model_validate_json(args.input.read_bytes())
        result = analyze(document)
    except (BackendError, ValidationError) as exc:
        error = (
            exc.as_dict()
            if isinstance(exc, BackendError)
            else {"code": "INPUT_INVALID", "message": str(exc)}
        )
        diagnostic = {"error": error}
        if isinstance(exc, PDeltaNonconvergence):
            print(json.dumps({**diagnostic, "history": [r.model_dump() for r in exc.history]}))
        else:
            print(json.dumps(diagnostic, ensure_ascii=False))
        return 2
    # Do not leave a partial success artifact after failed analysis.
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(result.model_dump_json(indent=2))
    print(json.dumps({"output": str(args.output.resolve()), "input_hash": result.input_hash}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
