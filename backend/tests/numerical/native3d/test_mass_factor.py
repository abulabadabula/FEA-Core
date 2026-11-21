import json

import numpy as np
import pytest

from fea_backend.domain.advanced3d import MassDefinition, ModalSettings
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import dependency, projection, source_hash
from fea_backend.solvers.native.advanced3d.mass import assemble_mass
from fea_backend.solvers.native.advanced3d.mass_factor import assemble_mass_factor
from fea_backend.solvers.native.advanced3d.modal import solve_modal
from fea_backend.solvers.native.advanced3d.sparse_mass_range import factor_accessible_mass
from fea_backend.solvers.native.connected3d.verification import POLICY, floor_benchmark
from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled
from tests.evidence import completion_evidence


def check_factor(model, definition):
    result = assemble_mass_factor(model, definition)
    ordinary = assemble_mass(model, definition)
    assert np.array_equal(result.mass.matrix.toarray(), ordinary.matrix.toarray())
    assert result.mass.contributions == ordinary.contributions
    assert result.mass.input_hash == dependency(model, definition)
    assert result.runtime_source_hash == source_hash()
    assert (result.factor @ result.factor.T).toarray() == pytest.approx(ordinary.matrix.toarray())
    assert tuple(b.contribution for b in result.blocks) == ordinary.contributions
    assert result.blocks[0].start == 0
    assert result.blocks[-1].stop == result.factor.shape[1]
    assert all(a.stop == b.start for a, b in zip(result.blocks, result.blocks[1:], strict=False))
    return result


@pytest.mark.parametrize("kind", ["nodal", "self", "load", "mixed"])
def test_mass_sources_keep_matrix_and_provenance(kind):
    doc = benchmark_model()
    doc["loads"][0]["force"] = [0, -9810, 0]
    kwargs = {}
    if kind in ("self", "mixed"):
        kwargs["element_self_mass"] = True
    if kind in ("nodal", "mixed"):
        kwargs["nodal"] = ({"node_id": "node:j", "mass_kg": 1000},)
    if kind in ("load", "mixed"):
        kwargs.update(
            load_patterns=({"pattern_id": "pattern:1", "factor": 1},),
            projection=(0, -1, 0),
            gravity_m_s2=9.81,
        )
    result = check_factor(compiled(doc, POLICY), MassDefinition(**kwargs))
    expected = {"nodal": 1000, "self": 235.5, "load": 1000, "mixed": 2235.5}[kind]
    assert sum(c.mass_kg for c in result.mass.contributions) == pytest.approx(expected)


def test_rigid_offset_roots_match_independent_rotational_energy():
    doc = benchmark_model()
    doc["elements"][0]["end_geometry"] = dict(
        rigid_length_i=0.4, rigid_length_j=0.3, offset_i=[0, 0.2, 0], offset_j=[0, 0.2, 0]
    )
    model = compiled(doc, POLICY)
    result = check_factor(model, MassDefinition(element_self_mass=True))
    velocity = np.zeros(len(model.dof_map.entries))
    for node in model.nodes:
        values = (-node.coordinates[1], node.coordinates[0], 0, 0, 0, 1)
        velocity[list(node.dof_indices)] = values
    expected = 78.5 * (
        0.4**3 / 3
        + 0.2**2 * 0.4
        + (3**3 - 2.7**3) / 3
        + 0.2**2 * 0.3
        + 2.3 / 2 * (0.4**2 + 2.7**2 + 2 * 0.2**2)
    )
    actual = float(np.linalg.norm(result.factor.T @ velocity) ** 2)
    assert actual == pytest.approx(expected, rel=1e-12)
    assert [b.contribution.distribution for b in result.blocks].count("rigid_line") == 2
    (completion_evidence("R13") / "rigid-factor.json").write_text(
        json.dumps(
            dict(
                expected=expected,
                actual=actual,
                matrix_relative_error=result.matrix_relative_error,
                shape=result.factor.shape,
                nnz=result.factor.nnz,
                engineering_scale_qualified=False,
            )
        ),
        encoding="utf-8",
    )


def test_mpc_factor_range_matches_dense_accessible_mass():
    model = compiled(floor_benchmark(), POLICY)
    definition = MassDefinition(nodal=tuple(dict(node_id=f"t{i}", mass_kg=1000) for i in range(3)))
    result = check_factor(model, definition)
    T = projection(model, 600)
    Mr = T.T @ result.mass.matrix @ T
    F = T.T @ result.factor
    assert (F @ F.T).toarray() == pytest.approx(Mr.toarray())
    influence = np.array(
        [[float(e.dof == d) for d in ("UX", "UY", "UZ")] for e in model.dof_map.entries]
    )
    accessible = factor_accessible_mass(F, np.asarray(T.T @ result.mass.matrix @ influence))
    dense = solve_modal(model, definition, ModalSettings(modes=3)).result
    assert accessible.accessible_mass == pytest.approx(
        [d.accessible_mass_kg for d in dense.direction_mass], rel=1e-9
    )
    assert accessible.accessible_mass == pytest.approx([3000, 3000, 3000])


@pytest.mark.parametrize("kwargs", [{"max_columns": 2}, {"max_nnz": 2}])
def test_factor_storage_rejected(kwargs):
    with pytest.raises(BackendError) as error:
        assemble_mass_factor(
            compiled(benchmark_model(), POLICY), MassDefinition(element_self_mass=True), **kwargs
        )
    assert error.value.code == "SPARSE_MASS_BUDGET"


def test_cancellation_during_physical_root_collection():
    calls = 0

    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= 3

    with pytest.raises(BackendError) as error:
        assemble_mass_factor(
            compiled(benchmark_model(), POLICY),
            MassDefinition(element_self_mass=True),
            cancelled=cancelled,
        )
    assert calls == 3
    assert error.value.code == "ANALYSIS_CANCELLED"


def test_input_changes_bind_new_factor_dependency():
    model = compiled(benchmark_model(), POLICY)
    a = assemble_mass_factor(model, MassDefinition(nodal=({"node_id": "node:j", "mass_kg": 1},)))
    b = assemble_mass_factor(model, MassDefinition(nodal=({"node_id": "node:j", "mass_kg": 2},)))
    assert a.mass.input_hash != b.mass.input_hash
    assert a.blocks != b.blocks


@pytest.mark.parametrize("kind", ["triangle-membrane", "quad-membrane", "quad-shell"])
def test_surface_roots_match_area_and_first_moment(kind):
    from fea_backend.solvers.native.shell.verification import planar_benchmark

    model = compiled(planar_benchmark(kind), POLICY)
    result = check_factor(model, MassDefinition(element_self_mass=True))
    expected, first = 0.0, np.zeros(3)
    for element in model.elements:
        p = np.array([model.nodes[i].coordinates for i in element.node_indices])
        material = next(m for m in model.materials if m.id == element.section.material_id)
        density = material.mass_density * element.section.thickness
        for i in range(1, len(p) - 1):
            area = np.linalg.norm(np.cross(p[i] - p[0], p[i + 1] - p[0])) / 2
            expected += density * area
            first += density * area * (p[0] + p[i] + p[i + 1]) / 3
    actual, actual_first = 0.0, np.zeros(3)
    diagonal = np.asarray(result.factor.multiply(result.factor).sum(axis=1)).ravel()
    for node in model.nodes:
        i = next(i for i in node.dof_indices if model.dof_map.entries[i].dof.startswith("U"))
        actual += diagonal[i]
        actual_first += diagonal[i] * np.asarray(node.coordinates)
    assert actual == pytest.approx(expected)
    assert actual_first == pytest.approx(first)


def test_uniform_load_with_rigid_ends_preserves_total_mass():
    from fea_backend.solvers.native.connected3d.verification import rigid_benchmark

    model = compiled(rigid_benchmark(distributed=True), POLICY)
    definition = MassDefinition(
        load_patterns=({"pattern_id": "pattern:1", "factor": 1},),
        projection=(0, -1, 0),
        gravity_m_s2=9.81,
    )
    result = check_factor(model, definition)
    assert sum(c.mass_kg for c in result.mass.contributions) == pytest.approx(3000 / 9.81)


@pytest.mark.parametrize("fault", ["unknown", "density", "negative", "duplicate"])
def test_existing_mass_refusals_are_preserved(fault):
    doc = benchmark_model()
    definition = MassDefinition(element_self_mass=True)
    expected = "MASS_DENSITY_REQUIRED"
    if fault == "density":
        doc["materials"][0].pop("mass_density")
    elif fault == "unknown":
        definition = MassDefinition(nodal=({"node_id": "absent", "mass_kg": 1},))
        expected = "MASS_NODE_UNKNOWN"
    else:
        doc["loads"][0]["force"] = [0, -1000, 0]
        if fault == "duplicate":
            doc["gravity"] = [0, -9.81, 0]
            doc["load_patterns"][0]["self_weight_multiplier"] = 1
        definition = MassDefinition(
            element_self_mass=fault == "duplicate",
            load_patterns=({"pattern_id": "pattern:1", "factor": 1},),
            projection=(0, 1, 0),
            gravity_m_s2=9.81,
        )
        expected = "MASS_DOUBLE_SELF_WEIGHT" if fault == "duplicate" else "MASS_NEGATIVE_PROJECTION"
    with pytest.raises(BackendError) as error:
        assemble_mass_factor(compiled(doc, POLICY), definition)
    assert error.value.code == expected


def test_corrupt_root_is_rejected_by_matrix_agreement(monkeypatch):
    from fea_backend.solvers.native.advanced3d import mass_factor

    ordinary = mass_factor._assemble_mass

    def corrupt(model, definition, *, root, recorded):
        return ordinary(
            model,
            definition,
            root=lambda indices, values: root(indices, values * 2),
            recorded=recorded,
        )

    monkeypatch.setattr(mass_factor, "_assemble_mass", corrupt)
    with pytest.raises(BackendError) as error:
        assemble_mass_factor(
            compiled(benchmark_model(), POLICY), MassDefinition(element_self_mass=True)
        )
    assert error.value.code == "SPARSE_MASS_FACTOR_MISMATCH"
