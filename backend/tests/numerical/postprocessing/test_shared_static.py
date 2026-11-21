import pytest

from fea_backend.domain.compilation import CompileSettings, PrescribedDisplacement
from fea_backend.postprocessing.processor import normalize
from fea_backend.solvers.native.verification import benchmark_model
from fea_backend.solvers.registry import production_registry
from tests.numerical.postprocessing.helpers import planned, point, spatial


@pytest.fixture(scope="module")
def registry():
    value = production_registry(("native-2d", "pynite-3d"))
    assert len(value.available()) == 2, value.excluded
    return value


@pytest.mark.parametrize("kind", ["tip", "udl", "released", "self_weight", "oblique"])
def test_common_planar_native_and_real_pynite_results(registry, kind):
    value = benchmark_model()
    if kind in {"udl", "released"}:
        value["loads"] = [
            dict(
                id="q",
                kind="uniform_frame",
                pattern_id="pattern:1",
                target_id="member:1",
                coordinate_system="global",
                value=[0, -5000, 0],
            )
        ]
    if kind == "released":
        value["supports"].append(dict(node_id="node:j", fixed_dofs=["UX", "UY", "RZ"]))
        value["elements"][0].update(releases_i=["RZ"], releases_j=["RZ"])
    if kind == "self_weight":
        value["loads"] = []
        value["gravity"] = [0, -10, 0]
        value["load_patterns"][0]["self_weight_multiplier"] = 2
    if kind == "oblique":
        value["nodes"][1]["coordinates"] = [1.8, 2.4, 0]
    results = []
    for document, engine in ((value, "native-2d"), (spatial(value), "pynite-3d")):
        raw, manifest, model, plan = planned(registry, document, engine=engine, stations=5)
        bundle = normalize(raw, manifest, model=model, plan=plan)
        assert bundle.quality == "passed", bundle.issues
        results.append(bundle)
    for field, components in (
        ("nodal_translation", (0, 1)),
        ("nodal_rotation", (2,)),
        ("support_force", (0, 1)),
        ("support_moment", (2,)),
    ):
        for node in ("node:i", "node:j"):
            left, right = (point(r, field, entity=node) for r in results)
            for index in components:
                assert left.availability[index] == right.availability[index]
                if left.availability[index]:
                    assert left.components[index] == pytest.approx(
                        right.components[index], rel=2e-10, abs=1e-8
                    )
    for field, components in (
        ("member_force", (0, 1)),
        ("member_moment", (2,)),
        ("member_displacement", (0, 1)),
        ("member_rotation", (2,)),
    ):
        a = [r for r in results[0].fields if r.field == field]
        b = [r for r in results[1].fields if r.field == field]
        for row in a:
            other = min(b, key=lambda r: abs(r.station - row.station))
            assert other.station == pytest.approx(row.station, abs=1e-10)
            for index in components:
                assert row.components[index] == pytest.approx(
                    other.components[index], rel=2e-10, abs=1e-8
                )


def test_coarse_grid_recovers_between_grid_moment_extremum_and_release_slopes(registry):
    value = benchmark_model()
    value["loads"] = [
        dict(
            id="q",
            kind="uniform_frame",
            pattern_id="pattern:1",
            target_id="member:1",
            coordinate_system="local",
            value=[0, -5000, 0],
        )
    ]
    value["supports"].append(dict(node_id="node:j", fixed_dofs=["UX", "UY", "RZ"]))
    value["elements"][0].update(releases_i=["RZ"], releases_j=["RZ"])
    raw, manifest, model, plan = planned(registry, value, stations=2)
    assert [s.x for s in raw.native_data.members[0].cases[0].samples] == [0, 3]
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed"
    middle = point(bundle, "member_moment", station=1.5)
    assert middle.components[2] == pytest.approx(5000 * 3**2 / 8, rel=1e-11)
    assert point(bundle, "member_rotation", station=0).components[2] == pytest.approx(
        -5000 * 3**3 / (24 * 200e9 * 8.33e-6), rel=1e-10
    )
    assert point(bundle, "nodal_rotation", entity="node:i").components[2] == 0
    assert bundle.normalization.summary.extrema_basis == "uniform_EB_polynomial_candidates"


@pytest.mark.parametrize("value", [0.001, -0.0003])
def test_prescribed_displacement_support_work_and_balance(registry, value):
    document = benchmark_model()
    settings = CompileSettings(
        prescribed_displacements=(PrescribedDisplacement(node_id="node:i", dof="UY", value=value),)
    )
    raw, manifest, model, plan = planned(registry, document, compile_settings=settings)
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed", bundle.issues
    assert point(bundle, "nodal_translation", entity="node:i").components[1] == value
    assert all(
        m.unit in {"N", "N*m", "m", "rad", "J", "relative"}
        for m in bundle.normalization.quality.metrics
    )


def test_masks_for_truss_missing_rotation_out_of_plane_and_free_reactions(registry):
    document = benchmark_model()
    document["sections"][0] = dict(id="sec:1", kind="truss2d", material_id="mat:1", A=0.01)
    document["elements"][0]["kind"] = "truss2d"
    document["supports"] = [
        dict(node_id="node:i", fixed_dofs=["UX", "UY"]),
        dict(node_id="node:j", fixed_dofs=["UY"]),
    ]
    document["loads"][0]["force"] = [1000, 0, 0]
    raw, manifest, model, plan = planned(registry, document)
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed", bundle.issues
    rotation = point(bundle, "nodal_rotation", entity="node:j")
    assert rotation.components == (None, None, None) and rotation.availability == (
        False,
        False,
        False,
    )
    force = point(bundle, "support_force", entity="node:j")
    assert force.components == (None, 0.0, None)
    assert point(bundle, "member_force").components == (
        pytest.approx(1000.0, rel=2e-11),
        None,
        None,
    )
    assert point(bundle, "member_axial_stress").components == (pytest.approx(100000.0, rel=2e-11),)
    assert point(bundle, "member_moment").components == (None, None, None)


def test_positive_x_face_signs_have_independent_equilibrium_basis(registry):
    value = benchmark_model()
    value["loads"][0]["force"] = [1000, -1000, 0]
    raw, manifest, model, plan = planned(registry, value)
    bundle = normalize(raw, manifest, model=model, plan=plan)
    section = point(bundle, "member_force", station=0)
    assert section.components == (
        pytest.approx(1000.0, rel=2e-11),
        pytest.approx(-1000, rel=2e-11),
        None,
    )
    assert point(bundle, "member_moment", station=0).components[2] == pytest.approx(-3000)
    # For a left free-body cut: end action + section force = 0; Mz' = -Vy.
    end = raw.native_data.members[0].cases[0].end_actions
    assert section.components[0] + end[0] == pytest.approx(0)
    assert section.components[1] + end[1] == pytest.approx(0)
    assert point(bundle, "member_moment", station=3).components[2] == pytest.approx(0, abs=1e-8)
