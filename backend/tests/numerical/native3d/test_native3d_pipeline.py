import builtins
import json
import subprocess
import sys
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from fea_backend.domain.compilation import CompileSettings
from fea_backend.domain.contracts import RawResult
from fea_backend.domain.execution import ProcessLimits, SolveContext
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.results import PostprocessSettings
from fea_backend.errors import BackendError
from fea_backend.postprocessing.processor import normalize
from fea_backend.solvers.native.frame3d.adapter import Native3DAdapter
from fea_backend.solvers.native.frame3d.verification import benchmark_model, verification_report
from fea_backend.solvers.registry import production_registry
from tests.numerical.postprocessing.helpers import planned


@pytest.fixture(scope="module")
def spatial_registry():
    registry = production_registry(("native-3d",))
    assert [v.capabilities.engine for v in registry.available()] == ["native-3d"]
    return registry


@pytest.mark.parametrize(
    "mode", ["point", "uniform", "selfweight", "release", "settlement", "split"]
)
def test_native3d_shared_normalization(spatial_registry, mode):
    value = benchmark_model()
    settings = None
    if mode in {"uniform", "release"}:
        value["loads"] = [
            dict(
                id="udl:1",
                kind="uniform_frame",
                pattern_id="pattern:1",
                target_id="member:1",
                coordinate_system="local",
                value=[100, -500, 300],
            )
        ]
    if mode == "selfweight":
        value["gravity"] = [0, 0, -10]
        value["loads"] = []
        value["load_patterns"][0]["self_weight_multiplier"] = 1
    if mode == "release":
        value["elements"][0].update(releases_i=["RY", "RZ"], releases_j=["RY", "RZ"])
        value["supports"] = [
            dict(node_id=n, fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"])
            for n in ("node:i", "node:j")
        ]
    if mode == "settlement":
        settings = CompileSettings.model_validate(
            dict(prescribed_displacements=[dict(node_id="node:i", dof="UY", value=0.002)])
        )
    if mode == "split":
        # Source is already explicitly segmented; opt-in implicit splits tested below separately.
        value["nodes"].append(dict(id="node:m", coordinates=[1.5, 0, 0]))
        value["elements"][0]["node_ids"] = ["node:i", "node:m"]
        value["elements"].append(
            dict(id="member:2", kind="frame3d", node_ids=["node:m", "node:j"], section_id="sec:1")
        )
    raw, manifest, model, plan = planned(
        spatial_registry, value, engine="native-3d", compile_settings=settings
    )
    assert raw.spatial_data.engine == "native-3d"
    assert raw.spatial_data.schema_version == "fea-native3d-raw/1.0"
    assert RawResult.model_validate_json(raw.model_dump_json()) == raw
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed", bundle.normalization.quality
    assert bundle.manifest.engine == "native-3d"
    tip = next(
        r for r in bundle.fields if r.field == "nodal_translation" and r.entity_id == "node:j"
    )
    if mode == "point":
        assert tip.components[1] == pytest.approx(-0.005625, rel=2e-11)
    if mode == "settlement":
        assert tip.components[1] == pytest.approx(-0.003625, rel=2e-11)


def test_native3d_result_sign_binding_and_tampering(spatial_registry):
    raw, manifest, model, plan = planned(spatial_registry, benchmark_model(), engine="native-3d")
    value = raw.model_dump(mode="json")
    value["spatial_data"]["section_sign_convention"] = "pynite-3.2.0-public"
    with pytest.raises(ValidationError):
        RawResult.model_validate(value)
    value = raw.model_dump(mode="json")
    value["spatial_data"]["submembers"][0]["cases"][0]["samples"][1]["local_force"][1] += 100
    changed = RawResult.model_validate(value)
    assert normalize(changed, manifest, model=model, plan=plan).quality == "failed"
    data = raw.spatial_data.model_copy(update={"plan_id": uuid4()})
    with pytest.raises(BackendError) as error:
        normalize(raw.model_copy(update={"spatial_data": data}), manifest, model=model, plan=plan)
    assert error.value.code == "RESULT_BINDING_INVALID"


def test_native3d_derived_combination_and_envelope(spatial_registry):
    policy = PostprocessSettings.model_validate(
        dict(
            combinations=[dict(id="comb:1", terms=[dict(case_id="case:1", factor=-2)])],
            envelopes=[dict(id="env:1", case_ids=["case:1", "comb:1"])],
        )
    )
    raw, manifest, model, plan = planned(
        spatial_registry, benchmark_model(), engine="native-3d", policy=policy
    )
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed"
    tip = next(
        r
        for r in bundle.fields
        if r.field == "nodal_translation" and r.entity_id == "node:j" and r.case_id == "comb:1"
    )
    assert tip.components[1] == pytest.approx(0.01125, rel=2e-11)
    assert bundle.normalization.envelopes


def test_native3d_has_no_vendor_runtime_dependency(monkeypatch):
    original = builtins.__import__

    def guarded(name, *args, **kwargs):
        if name.lower().startswith("pynite") or "pynite_adapter" in name:
            raise AssertionError("Native engine imported Pynite")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded)
    registry = production_registry(("native-3d",))
    assert len(registry.available()) == 1
    report = verification_report(Native3DAdapter())
    assert len(report["observations"]) >= 22


def test_native3d_failed_actual_adapter_gate_advertises_no_capability(monkeypatch):
    def broken(*args, **kwargs):
        raise BackendError("RESULT_INPUT_INVALID", "Synthetic failed adapter")

    monkeypatch.setattr(Native3DAdapter, "normalize_results", broken)
    registry = production_registry(("native-3d",))
    assert not registry.available()
    assert registry.excluded


def test_native3d_prepared_payload_tamper_and_unknown_option(spatial_registry):
    _, _, model, plan = planned(spatial_registry, benchmark_model(), engine="native-3d")
    adapter = Native3DAdapter()
    prepared = adapter.prepare(model, plan).model_copy(update={"payload": b"{}"})
    with pytest.raises(BackendError) as error:
        adapter.solve(prepared, uuid4())
    assert error.value.code == "PLAN_INTEGRITY_INVALID"
    from fea_backend.domain.planning import SolverOption

    issues = adapter.validate(model, (SolverOption(name="guessed_shear_area", value=1.0),))
    assert issues and issues[0].code == "NATIVE3D_SETTINGS_UNSUPPORTED"


def test_native3d_cli_runs_existing_frozen_contract(tmp_path):
    root = Path(__file__).resolve().parents[3]
    model = tmp_path / "spatial.json"
    model.write_text(
        CanonicalModel.model_validate(benchmark_model()).model_dump_json(), encoding="utf-8"
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "fea_backend.cli",
            "solve-model",
            str(model),
            "--engine",
            "native-3d",
            "--request",
            str(root / "examples/plans/static-normalized-request.json"),
            "--revision-id",
            str(UUID(int=24)),
            "--normalize",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    data = json.loads(result.stdout)
    assert data["quality"] == "passed" and data["manifest"]["engine"] == "native-3d"


@pytest.mark.windows_process
def test_native3d_real_isolated_worker_and_provenance(tmp_path, spatial_registry):
    from fea_backend.workers.runner.numerical import execute

    raw, _, model, plan = planned(spatial_registry, benchmark_model(), engine="native-3d")
    context = SolveContext(
        model=CanonicalModel.model_validate(json.loads(model.canonical_snapshot)["model"]),
        plan=plan,
        attempt_id=raw.attempt_id,
        result_id=uuid4(),
        limits=ProcessLimits(wall_seconds=60, cpu_seconds=60, memory_mib=512),
    )
    header, measurements = execute(context, tmp_path / "native3d-attempt")
    assert measurements.exit_code == 0 and measurements.error_code is None
    assert header.quality == "passed" and header.manifest.engine == "native-3d"
    from fea_backend.application.result_queries.codec import read_file_rows

    rows = list(
        read_file_rows(
            tmp_path / "native3d-attempt/output/fields.bin", header.fields_index, header.field_rows
        )
    )
    tip = next(r for r in rows if r.field == "nodal_translation" and r.entity_id == "node:j")
    assert tip.components[1] == pytest.approx(-0.005625, rel=2e-11)
