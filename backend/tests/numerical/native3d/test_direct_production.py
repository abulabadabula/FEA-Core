"""Independent SDOF response, unsampled peaks, indexed transport and rejected-step traces."""

import json
import math
from uuid import uuid4

import numpy as np
import pytest

from fea_backend.domain.direct_history import DirectHistoryDefinition
from fea_backend.domain.direct_history_task import FrozenDirectTask, DirectMetadata, DirectStoredBlock
from fea_backend.domain.inelastic3d import DirectHistorySettings, StaticPathSettings
from fea_backend.domain.serialization import contract_hash, digest
from fea_backend.errors import DirectNumericalError
from fea_backend.postprocessing.direct_index import write_direct_artifact
from fea_backend.solvers.native.advanced3d.direct_history_api import run_direct_history
from fea_backend.solvers.native.connected3d.verification import POLICY
from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled
from fea_backend.solvers.native.advanced3d.material_static_api import run_material_static
from fea_backend.solvers.native.shell.verification import surface_benchmark


def problem(stride=1, iterations=30):
    model = compiled(benchmark_model(), POLICY)
    settings = DirectHistorySettings.model_validate(dict(id="direct", constitutive=dict(hinges=[dict(
        id="hinge", element_id="member:1", end="I", axis="RZ", stiffness_nm_rad=1e7,
        yield_moment_nm=1e30, hardening_ratio=0.02)]),
        mass=dict(nodal=[dict(node_id="node:j", mass_kg=1000)]),
        grid=dict(dt=0.01, steps=80, output_stride=stride, excitations=[dict(direction="UY", scale_m_s2=2.0,
            extrapolation="reject", function=dict(id="record", kind="time_history", damping=0.0,
                points=[[0.0, 1.0], [1.0, 1.0]]))]), newton=dict(max_iterations=iterations)))
    return model, settings


@pytest.mark.parametrize("stride", [1, 3])
def test_checked_direct_series_flexibility_and_indexed_unsampled_peaks(tmp_path, stride):
    model, settings = problem(stride)
    receipt = run_direct_history(model, settings)
    index = receipt.dof_keys.index(("node:j", "UY"))
    # Condense massless rotations independently: EB bending and series hinge flexibility add.
    compliance = 3.0**3 / (3 * 200e9 * 8e-6) + 3.0**2 / 1e7
    omega = math.sqrt(1 / (1000 * compliance))
    phase = 2 * math.atan(omega * settings.grid.dt / 2)
    expected = -2 / omega**2 * (1 - np.cos(np.arange(81) * phase))
    assert [s.displacements[index] for s in receipt.raw.samples] == pytest.approx(
        [expected[s.step] for s in receipt.raw.samples], rel=1e-10, abs=1e-13)
    extrema = receipt.raw.displacement_extrema
    assert extrema.minima[index] == pytest.approx(float(expected.min()), rel=1e-10)
    assert extrema.minimum_internal_steps[index] == int(expected.argmin())
    assert receipt.quality.committed_steps == 81
    if stride == 3:
        assert extrema.minimum_internal_steps[index] not in {s.step for s in receipt.raw.samples}
    definition = DirectHistoryDefinition(material_policy="fixed_geometry_bilinear_hinge_dynamics", settings=settings,
        hinge_sources=({"hinge_id": "hinge", "stiffness_basis": "independent series spring fixture",
            "yield_basis": "elastic-limit fixture", "hardening_basis": "explicit fixture"},),
        initial_state="zero_displacement_zero_velocity_unstrained", line_search="armijo_20_halvings_fixed_time_step")
    # Local packaging fixture only; this does not impersonate a durable plan or authority.
    source = FrozenDirectTask(definition=definition, wall_time_seconds=30, memory_mib=256,
        source_plan_id=uuid4(), source_plan_hash="sha256:" + "0" * 64, revision_id=model.revision_id,
        compiled_hash=model.compiled_hash, runtime_source_hash=receipt.runtime_source_hash)
    target = tmp_path / "direct.json"
    summary = write_direct_artifact(source, receipt, target, 67108864, lambda: None, model)
    data = target.read_bytes()
    assert summary.index.artifact_bytes == len(data)
    assert summary.index.artifact_checksum == digest(data)
    assert len(summary.index.blocks) > 1
    metadata_range = summary.index.metadata
    metadata_bytes = data[metadata_range.offset:metadata_range.offset + metadata_range.length]
    assert digest(metadata_bytes) == metadata_range.checksum
    metadata = DirectMetadata.model_validate_json(metadata_bytes)
    assert metadata.receipt_hash == contract_hash(receipt)
    assert metadata.geometry is not None
    parsed = json.loads(data)
    samples = []
    for offset, reference in enumerate(summary.index.blocks):
        block_bytes = data[reference.offset:reference.offset + reference.length]
        assert digest(block_bytes) == reference.checksum
        block = DirectStoredBlock.model_validate_json(block_bytes)
        assert json.loads(block_bytes) == parsed["blocks"][offset]
        samples.extend(block.samples)
    assert tuple(samples) == receipt.raw.samples


def test_checked_direct_failure_retains_only_bounded_uncommitted_step_trace():
    model, settings = problem(iterations=2)
    with pytest.raises(DirectNumericalError) as failure:
        run_direct_history(model, settings)
    diagnostic = failure.value.diagnostic
    assert failure.value.code == "NONLINEAR_NONCONVERGENCE"
    assert diagnostic.failed_step == 1
    assert diagnostic.failed_time == settings.grid.dt
    assert diagnostic.last_committed_step == 0
    assert len(diagnostic.iterations) == 2
    assert diagnostic.state_policy == "uncommitted_trial_discarded"
    assert all(row.residual is not None and math.isfinite(row.residual) for row in diagnostic.iterations)
    assert "displacements" not in diagnostic.model_dump_json()


def test_checked_series_hinge_static_receipt_matches_independent_flexibility():
    doc = benchmark_model()
    doc["loads"][0]["force"] = [0.0, 1.0, 0.0]
    model = compiled(doc, POLICY)
    settings = StaticPathSettings.model_validate(dict(id="static", case_id="case:1", control="load",
        targets=[100.0, 400.0, 0.0, -400.0], constitutive=dict(hinges=[dict(id="hinge", element_id="member:1",
            end="I", axis="RZ", stiffness_nm_rad=1e7, yield_moment_nm=1e30, hardening_ratio=0.02)])))
    receipt = run_material_static(model, settings)
    index = receipt.dof_keys.index(("node:j", "UY"))
    compliance = 3.0**3 / (3 * 200e9 * 8e-6) + 3.0**2 / 1e7
    assert [s.displacements[index] for s in receipt.raw.samples] == pytest.approx(
        [force * compliance for force in settings.targets], rel=1e-11, abs=1e-14)
    assert receipt.raw.algorithm == "native-material-static-armijo/2"
    assert len(receipt.quality.sample_residuals) == 4


def test_checked_layered_static_receipt_matches_independent_uniaxial_j2_curve():
    doc = surface_benchmark("Shell-Thick")
    doc["supports"] = [dict(node_id=f"n{i}", fixed_dofs=["UZ", "RX", "RY"]
        + (["UX", "UY"] if i == 0 else ["UX"] if i == 3 else [])) for i in range(4)]
    doc["loads"] = [dict(id=f"load{i}", kind="nodal", pattern_id="pattern", target_id=f"n{i}",
        force=[0.5, 0.0, 0.0], moment=[0.0, 0.0, 0.0]) for i in (1, 2)]
    layer = dict(thickness=0.05, E=1e7, nu=0.0, yield_stress=100.0, hardening_pa=1e5)
    settings = StaticPathSettings.model_validate(dict(id="wall", case_id="case", control="displacement",
        control_node="n1", control_dof="UX", targets=[1e-6, 1e-4, 2e-4],
        constitutive=dict(shells=[dict(element_id="shell", layers=[layer, layer])])))
    receipt = run_material_static(compiled(doc, POLICY), settings)
    for sample in receipt.raw.samples:
        strain = sample.target
        stress = 1e7 * strain if strain <= 1e-5 else 100 + 1e7 * 1e5 / (1e7 + 1e5) * (strain - 1e-5)
        assert sample.load_factor == pytest.approx(stress * 0.1, rel=1e-8)
        assert sample.base_wrench_global_origin[0] == pytest.approx(-stress * 0.1, rel=1e-8)
    assert len(receipt.quality.sample_residuals) == 3
