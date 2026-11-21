"""Executable profile discovery and finite-coordinate preflight acceptance."""

import math
from uuid import UUID

import pytest

from fea_backend.domain.mesh import MESH_PROFILES, MeshCapabilities, MeshRequest, MeshSettings
from fea_backend.domain.serialization import content_hash
from fea_backend.preprocessing.meshing import build_mesh, implementation_hash
from fea_backend.solvers.native.plane_verification import benchmark_model
from tests.numerical.meshing.test_boundary import source as boundary_source


def settings_for(profile, scale=1.0, topology="plane4"):
    data = dict(generator=profile.generator, generator_version=profile.generator_version)
    if profile.target_size_required:
        data.update(target_size_m=scale / 2, generation=dict(output_topology=topology))
    return MeshSettings.model_validate(data)


def requested(profile, value=None, scale=1.0, topology="plane4"):
    if value is None:
        value = benchmark_model(
            "cst" if profile.generator == "explicit" and topology == "plane3" else "q4"
        )
    return MeshRequest.model_validate(
        dict(
            model=value,
            revision_id=str(UUID(int=218)),
            settings=settings_for(profile, scale, topology),
        )
    )


@pytest.mark.parametrize(
    "profile,topology",
    [(p, t) for p in MESH_PROFILES for t in p.topologies],
    ids=lambda p: p.generator_version if hasattr(p, "generator_version") else p,
)
def test_discovered_profiles_execute_their_advertised_topologies(profile, topology):
    req = requested(profile, topology=topology)
    before = req.model.model_dump_json()
    result = build_mesh(req)
    assert result.mesh is not None, result.quality.issues
    mesh = result.mesh
    assert mesh.generator_version == profile.generator_version
    assert {e.kind for e in mesh.elements} == {topology}
    assert mesh.revision_hash == content_hash(req.model)
    assert req.model.model_dump_json() == before
    assert not mesh.quality.analysis_ready and not mesh.quality.stability_checked
    if profile.target_size_required:
        assert max(c.maximum_edge_m for c in mesh.quality.cells) <= 0.5 * (1 + 1e-12)


@pytest.mark.parametrize("profile", MESH_PROFILES, ids=lambda p: p.generator_version)
def test_discovery_distinguishes_coarse_boundary_geometry_from_existing_mesh(profile):
    result = build_mesh(requested(profile, boundary_source()))
    if profile.subdivides_members:
        assert not profile.requires_compilable_source_mesh
        assert result.mesh is not None, result.quality.issues
        assert len(result.mesh.generation.member_spans) > 1
        assert {e.kind for e in result.mesh.elements if e.kind == "frame2d"} <= set(
            profile.member_kinds
        )
    else:
        assert result.mesh is None and not result.quality.passed
        assert profile.requires_compilable_source_mesh


@pytest.mark.parametrize("profile", MESH_PROFILES, ids=lambda p: p.generator_version)
def test_profile_size_requirements_are_enforced(profile):
    req = requested(profile)
    changed = req.settings.model_copy(
        update=dict(target_size_m=None if profile.target_size_required else 0.5)
    )
    result = build_mesh(req.model_copy(update=dict(settings=changed)))
    assert result.mesh is None
    assert result.quality.issues[0].code == "UNSUPPORTED_FEATURE"


@pytest.mark.parametrize("profile", MESH_PROFILES, ids=lambda p: p.generator_version)
@pytest.mark.parametrize("scale,opposite", [(1e160, False), (1e308, True)])
def test_finite_coordinates_that_overflow_geometry_return_source_diagnostics(
    profile, scale, opposite
):
    value = benchmark_model()
    for node in value["nodes"]:
        node["coordinates"] = [
            (2 * x - 1) * scale if opposite and axis < 2 else x * scale
            for axis, x in enumerate(node["coordinates"])
        ]
    req = requested(profile, value, scale)
    before = req.model.model_dump_json()
    result = build_mesh(req)
    assert (
        result.mesh is None and not result.quality.passed and not result.quality.topology_complete
    )
    assert math.isfinite(result.quality.effective_tolerance_m)
    issue = result.quality.issues[0]
    assert issue.code == "MESH_NUMERIC_RANGE" and issue.pointer == "/nodes"
    assert issue.entity_ids and set(issue.entity_ids) <= {n.id for n in req.model.nodes}
    assert req.model.model_dump_json() == before
    assert not result.quality.cells


@pytest.mark.parametrize("profile", MESH_PROFILES, ids=lambda p: p.generator_version)
@pytest.mark.parametrize("scale", [1e-6, 1e6])
def test_range_guard_retains_scale_aware_valid_meshes(profile, scale):
    value = benchmark_model()
    for node in value["nodes"]:
        node["coordinates"] = [x * scale for x in node["coordinates"]]
    result = build_mesh(requested(profile, value, scale))
    assert result.mesh is not None, result.quality.issues
    assert sum(c.area_m2 for c in result.quality.cells) == pytest.approx(scale * scale, rel=1e-12)


def test_old_capability_payloads_do_not_synthesize_profile_discovery():
    old = MeshCapabilities(implementation_hash=implementation_hash()).model_dump(mode="json")
    assert "profiles" not in old
    assert MeshCapabilities.model_validate(old).profiles == ()
    current = MeshCapabilities(implementation_hash=implementation_hash(), profiles=MESH_PROFILES)
    assert len(current.profiles) == 4
