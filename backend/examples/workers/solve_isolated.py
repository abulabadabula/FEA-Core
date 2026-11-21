"""Actual isolated numerical solve, without a database or publication claims."""

import argparse
import json
import tempfile
from pathlib import Path
from uuid import uuid4

from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.domain.contracts import PlanInput
from fea_backend.domain.execution import ProcessLimits, SolveContext
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner.numerical import execute


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", choices=("native-2d", "pynite-3d"), default="native-2d")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    filename = "cantilever.json" if args.engine == "native-2d" else "frame3d-cantilever.json"
    model = CanonicalModel.model_validate_json(
        (root / "examples/canonical" / filename).read_bytes()
    )
    request = PlanInput.model_validate(
        {
            "analysis": {
                "kind": "linear_static",
                "case_ids": ["case:1"],
                "output_fields": ["nodal_translation", "support_force", "member_force"],
                "wall_time_seconds": 30.0,
                "memory_mib": 512.0,
            },
            "solver": {"mode": "auto", "allowed_engines": [args.engine]},
            "settings": {"postprocessing": {}},
        }
    )
    preview = Planner(production_registry((args.engine,))).preview(
        model, uuid4(), content_hash(model), request, ResourceLimits()
    )
    if preview.plan is None:
        raise RuntimeError(preview.code)
    context = SolveContext(
        model=model,
        plan=preview.plan,
        attempt_id=uuid4(),
        result_id=uuid4(),
        limits=ProcessLimits(wall_seconds=30.0, cpu_seconds=25.0, memory_mib=512),
    )
    with tempfile.TemporaryDirectory(prefix="fea-example-") as temporary:
        header, measurements = execute(context, Path(temporary) / "attempt")
        print(
            json.dumps(
                {
                    "engine": args.engine,
                    "quality": header.quality,
                    "field_rows": header.field_rows,
                    "raw_checksum": header.manifest.raw_checksum,
                    "measurements": measurements.model_dump(mode="json"),
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
