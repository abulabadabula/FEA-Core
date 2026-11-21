import json
import os
from uuid import uuid4

import pytest
from pydantic import ValidationError

from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.application.result_queries.codec import read_file_rows
from fea_backend.domain.contracts import PlanInput
from fea_backend.domain.execution import ProcessLimits, SolveContext
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.solvers.native.frame3d.verification import benchmark_model as spatial_model
from fea_backend.solvers.native.verification import benchmark_model as native_model
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner.numerical import execute, validate_output

pytestmark = pytest.mark.windows_process


@pytest.fixture(scope="module")
def registry():
    return production_registry(("native-2d", "native-3d"))


def context(registry, engine="native-2d"):
    model = CanonicalModel.model_validate(
        native_model() if engine == "native-2d" else spatial_model()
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
            "solver": {"mode": "auto", "allowed_engines": [engine]},
            "settings": {"postprocessing": {}},
        }
    )
    preview = Planner(registry).preview(
        model, uuid4(), content_hash(model), request, ResourceLimits()
    )
    assert preview.plan is not None, preview
    return SolveContext(
        model=model,
        plan=preview.plan,
        attempt_id=uuid4(),
        result_id=uuid4(),
        limits=ProcessLimits(wall_seconds=30.0, cpu_seconds=25.0, memory_mib=512),
    )


@pytest.mark.parametrize("engine", ["native-2d", "native-3d"])
def test_real_isolated_solve_and_provenance(tmp_path, registry, engine):
    if os.name != "nt":
        return
    data = context(registry, engine)
    phases = []
    header, measurements = execute(data, tmp_path / "attempt", progress=phases.append)
    assert header.quality == "passed"
    assert measurements.error_code is None and measurements.exit_code == 0
    assert measurements.pid != os.getpid()
    assert measurements.log_bytes <= data.limits.log_bytes
    assert all(p.percent is None for p in phases)
    fields = list(
        read_file_rows(
            tmp_path / "attempt/output/fields.bin", header.fields_index, header.field_rows
        )
    )
    assert len(fields) == header.field_rows
    tip = next(
        row for row in fields if row.field == "nodal_translation" and row.entity_id == "node:j"
    )
    # Independent cantilever PL^3/(3EI), SI; different pinned baseline geometries.
    expected = (
        -1000 * 3**3 / (3 * 200e9 * 8e-6)
        if engine == "native-3d"
        else -1000 * 3**3 / (3 * 200e9 * 8.33e-6)
    )
    assert tip.components[1] == pytest.approx(expected, rel=1e-11, abs=1e-12)
    (tmp_path / "attempt/output/fields.bin").write_bytes(b"tampered")
    with pytest.raises(BackendError) as caught:
        validate_output(data, tmp_path / "attempt/output")
    assert caught.value.code == "RESULT_INTEGRITY_INVALID"


@pytest.mark.parametrize("topology", ["cst", "q4"])
@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
def test_real_isolated_plane_checks_complete_frozen_policy_and_points(tmp_path, topology, mode):
    from fea_backend.postprocessing.processor import checksum
    from tests.numerical.plane2d.test_production import planned as plane_planned

    raw, _, model, plan = plane_planned(
        production_registry(("native-plane-2d",)), topology=topology, mode=mode
    )
    data = SolveContext(
        model=CanonicalModel.model_validate(json.loads(model.canonical_snapshot)["model"]),
        plan=plan,
        attempt_id=raw.attempt_id,
        result_id=uuid4(),
        limits=ProcessLimits(wall_seconds=60, cpu_seconds=60, memory_mib=256),
    )
    header, measurements = execute(data, tmp_path / "plane")
    assert header.quality == "passed" and measurements.exit_code == 0
    assert measurements.pid != os.getpid()
    settings = plan.execution.settings.postprocessing
    assert header.normalization.policy_hash == checksum(settings.model_dump(mode="json"))
    output = tmp_path / "plane/output"
    rows = list(read_file_rows(output / "fields.bin", header.fields_index, header.field_rows))
    assert len(rows) == header.field_rows
    points = [r for r in rows if r.field == "plane_stress"]
    assert len(points) == (8 if topology == "cst" else 16)
    assert all(r.components[0] == pytest.approx(1200) and r.point_index is not None for r in points)
    # A threshold-only checksum omits combinations/envelopes/row budget and code pin.
    changed = header.model_dump(mode="json")
    changed["normalization"]["policy_hash"] = checksum(settings.policy.model_dump(mode="json"))
    (output / "header.json").write_text(json.dumps(changed), encoding="utf-8")
    with pytest.raises(BackendError) as caught:
        validate_output(data, output)
    assert caught.value.code == "RESULT_INTEGRITY_INVALID"


def test_limits_and_context_cannot_carry_credentials(registry):
    data = context(registry)
    value = json.loads(data.model_dump_json())
    value["database_url"] = "test-only"
    with pytest.raises(ValidationError):
        SolveContext.model_validate(value)
    with pytest.raises(ValidationError):
        SolveContext.model_validate(
            {
                **json.loads(data.model_dump_json()),
                "limits": {**data.limits.model_dump(), "memory_mib": 1024},
            }
        )


def test_frozen_model_tamper_fails_in_real_child(tmp_path, registry):
    if os.name != "nt":
        return
    data = context(registry)
    altered = data.model.model_copy(update={"loads": ()})
    with pytest.raises(BackendError) as caught:
        execute(data.model_copy(update={"model": altered}), tmp_path / "attempt")
    assert caught.value.code == "PLAN_INTEGRITY_INVALID"


@pytest.mark.parametrize(
    "case",
    [
        "cst-frame-stress",
        "q4-frame-strain",
        "cst-truss-strain",
        "q4-truss-stress",
        "single-release",
        "double-release",
    ],
)
def test_real_isolated_mixed_policy_members_points_and_rotations(tmp_path, case):
    from tests.numerical.plane2d.test_mixed_production import mixed
    from tests.numerical.plane2d.test_mixed_quality import cantilever, parallel

    if case.endswith("release"):
        value = cantilever(released=True, both=case == "double-release")
    else:
        topology, kind, mode = case.split("-")
        value = parallel(topology, "plane-" + mode, kind + "2d")
    raw, manifest, model, plan = mixed(production_registry(("native-plane-2d",)), value)
    data = SolveContext(
        model=CanonicalModel.model_validate(json.loads(model.canonical_snapshot)["model"]),
        plan=plan,
        attempt_id=raw.attempt_id,
        result_id=manifest.result_id,
        limits=ProcessLimits(wall_seconds=60, cpu_seconds=60, memory_mib=256),
    )
    header, measurements = execute(data, tmp_path / "mixed")
    assert header.quality == "passed" and measurements.exit_code == 0
    assert measurements.pid != os.getpid()
    rows = list(
        read_file_rows(tmp_path / "mixed/output/fields.bin", header.fields_index, header.field_rows)
    )
    assert len(rows) == header.field_rows
    assert {r.location for r in rows} >= {"member_station", "integration_point", "node", "support"}
    force = [r for r in rows if r.field == "member_force"]
    assert len(force) >= 5
    if not case.endswith("release"):
        assert all(
            r.components[0] == pytest.approx(10.92 if "strain" in case else 12) for r in force
        )
    assert (
        header.normalization.summary.extrema_basis
        == "member_polynomial_candidates_and_raw_integration_points"
    )
