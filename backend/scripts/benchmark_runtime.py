"""Fixed synthetic analytical workloads, real isolated children, measured local throughput.

This is an operator benchmark, never an API. It reports no SLA or unmeasured queue latency.
"""

import argparse
import hashlib
import json
import math
import os
import platform
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np
import scipy

from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.application.result_queries.codec import read_file_rows
from fea_backend.domain.contracts import PlanInput, RawResult, ResultField
from fea_backend.domain.execution import ProcessLimits, SolveContext
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner.numerical import execute

ROOT = Path(__file__).resolve().parents[1]


def percentile95(values):
    """Nearest-rank empirical p95; small sample count is explicitly retained."""
    return sorted(values)[math.ceil(0.95 * len(values)) - 1]


def run(samples, concurrency):
    if os.name != "nt":
        raise RuntimeError("Linux numerical process isolation remains unverified")
    registry = production_registry(("native-2d", "native-3d"))
    workloads = []
    for name, engine, tip, inertia in (
        ("cantilever", "native-2d", "node:2", 8.33e-6),
        ("frame3d-cantilever", "native-3d", "node:j", 8e-6),
    ):
        path = ROOT / f"examples/canonical/{name}.json"
        model = CanonicalModel.model_validate_json(path.read_bytes())
        request = PlanInput.model_validate(
            {
                "analysis": {
                    "kind": "linear_static",
                    "case_ids": ["case:1"],
                    "output_fields": ["nodal_translation", "support_force", "member_force"],
                    "wall_time_seconds": 120,
                    "memory_mib": 512,
                },
                "solver": {"mode": "auto", "allowed_engines": [engine]},
                "settings": {"postprocessing": {}},
            }
        )
        plan = (
            Planner(registry)
            .preview(model, uuid4(), content_hash(model), request, ResourceLimits())
            .plan
        )
        assert plan is not None
        workloads.append(
            (name, model, plan, tip, inertia, hashlib.sha256(path.read_bytes()).hexdigest())
        )
    observations = []
    with tempfile.TemporaryDirectory(prefix="fea-benchmark-") as temporary:

        def one(item):
            index, workload = item
            name, model, plan, tip, inertia, model_hash = workload
            context = SolveContext(
                model=model,
                plan=plan,
                attempt_id=uuid4(),
                result_id=uuid4(),
                limits=ProcessLimits(wall_seconds=120, cpu_seconds=120, memory_mib=512),
            )
            directory = Path(temporary) / str(index)
            started = perf_counter()
            header, measurements = execute(context, directory)
            elapsed = (perf_counter() - started) * 1000
            raw = RawResult.model_validate_json((directory / "output/raw.json").read_bytes())
            data = raw.native_data or raw.spatial_data
            assert data is not None and header.quality == "passed"
            if header.fields_index is not None:
                fields = list(
                    read_file_rows(
                        directory / "output/fields.bin", header.fields_index, header.field_rows
                    )
                )
            else:
                fields = [
                    ResultField.model_validate_json(line)
                    for line in (directory / "output/fields.jsonl").read_bytes().splitlines()
                ]
            uy = next(
                row.components[1]
                for row in fields
                if row.field == "nodal_translation" and row.entity_id == tip
            )
            # Euler-Bernoulli closed form; inputs explicitly fixed above, not solver-generated.
            expected = -1000 * 3**3 / (3 * 200e9 * inertia)
            assert uy is not None and math.isclose(uy, expected, rel_tol=1e-11, abs_tol=1e-12)
            return {
                "model": name,
                "engine": plan.solver.engine,
                "engine_version": plan.solver.engine_version,
                "adapter_version": plan.solver.adapter_version,
                "model_hash": "sha256:" + model_hash,
                "dofs": data.stiffness.size,
                "nnz": len(data.stiffness.data),
                "cases": len(data.cases),
                "field_rows": header.field_rows,
                "elapsed_ms": elapsed,
                "cpu_ms": measurements.cpu_ms,
                "peak_memory_bytes": measurements.peak_memory_bytes,
                "output_bytes": measurements.output_bytes,
                "uy": uy,
                "expected_uy": expected,
                "absolute_error": abs(uy - expected),
                "measurements": measurements.model_dump(mode="json"),
                "started_ms": (started - benchmark_start) * 1000,
                "finished_ms": (perf_counter() - benchmark_start) * 1000,
            }

        benchmark_start = started = perf_counter()
        tasks = list(enumerate(workload for _ in range(samples) for workload in workloads))
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            observations = list(pool.map(one, tasks))
        duration = perf_counter() - started
    config = StringIO()
    with redirect_stdout(config):
        np.show_config()
    return {
        "schema_version": "fea-runtime-benchmark/1",
        "scope": "isolated child + validation + files; no DB queue or HTTP",
        "platform": platform.platform(),
        "cpu": platform.processor(),
        "logical_cpus": os.cpu_count(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "blas_config": config.getvalue(),
        "blas_threads_per_child": 1,
        "concurrency": concurrency,
        "samples_per_model": samples,
        "duration_seconds": duration,
        "p95_method": "nearest rank; includes child startup; small synthetic workload",
        "p95_ms": percentile95([item["elapsed_ms"] for item in observations]),
        "completed_per_second": len(observations) / duration,
        "observations": observations,
        "source_sha256": {
            path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted((ROOT / "src").rglob("*.py"))
        },
        "lock_sha256": hashlib.sha256((ROOT / "uv.lock").read_bytes()).hexdigest(),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "sla": None,
        "queue_latency_ms": None,
        "unverified": [
            "large models",
            "production load",
            "Linux process isolation",
            "cloud hardware",
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", type=int, choices=range(2, 11), default=3)
    parser.add_argument("--concurrency", type=int, choices=range(1, 5), default=2)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    value = run(args.samples, args.concurrency)
    args.output.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"samples": len(value["observations"]), "p95_ms": value["p95_ms"]}))


if __name__ == "__main__":
    main()
