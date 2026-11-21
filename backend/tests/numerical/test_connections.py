"""Independent source connectivity and actual load-transfer references; no solver mocks."""

import copy
import json
from uuid import UUID

import pytest

from fea_backend.application.analysis_plans.planner import Planner, require_frozen_adapter
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.connections import (
    ConnectionCheckRequest,
    ConnectionCheckResult,
)
from fea_backend.domain.contracts import PlanInput, ResultManifest
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.preprocessing.connections import connection_capabilities, inspect_connections
from fea_backend.solvers.registry import production_registry
from scripts.connection_references import (
    benchmarks,
    coincident,
    frame_truss,
    mechanism,
    member_plane,
    unsupported_surface,
)


def check(model, **settings):
    return inspect_connections(
        ConnectionCheckRequest.model_validate(dict(model=model, settings=settings))
    )


@pytest.mark.parametrize("kind", ["frame2d", "truss2d"])
def test_plane_shares_only_translations_without_creating_rotations(kind):
    report = check(member_plane(kind))
    row = next(r for r in report.node_connections if r.node_id == "b")
    assert report.complete and not report.analysis_ready and not report.stability_checked
    assert row.profile_id == "members-plane-2d/1" and row.shared_dofs == ("UX", "UY")
    assert row.active_dofs == (("UX", "UY", "RZ") if kind == "frame2d" else ("UX", "UY"))
    assert next(a for a in row.attachments if a.element_id == "plane").active_dofs == ("UX", "UY")
    assert not report.catalog.production_enabled_by_report and not report.solver_selection_performed


def test_frame_truss_rotation_is_frame_only():
    m = frame_truss(True)
    before = copy.deepcopy(m)
    r = check(m)
    assert m == before and r.revision_hash == content_hash(CanonicalModel.model_validate(m))
    assert all(
        n.shared_dofs == ("UX", "UY") and n.active_dofs == ("UX", "UY", "RZ")
        for n in r.node_connections
    )
    assert ConnectionCheckResult.model_validate_json(r.model_dump_json()) == r


def test_distinct_coincident_ids_stay_distinct():
    r = check(coincident())
    assert len(r.coincident_pairs) == 2 and not r.node_connections
    for pair in r.coincident_pairs:
        assert (
            pair.distance == 0
            and not pair.automatically_merged
            and not pair.common_element_ids
            and not pair.declared_constraint_ids
        )
    assert not r.catalog.implicit_node_merge and not r.catalog.implicit_member_split


def test_local_releases_do_not_remove_original_joint_dofs_or_certify_stability():
    r = check(mechanism())
    joint = next(n for n in r.node_connections if n.node_id == "b")
    assert joint.shared_dofs == ("UX", "UY", "RZ")
    assert all(a.released_local_dofs == ("RZ",) for a in joint.attachments)
    assert not joint.releases_remove_global_dofs and not r.stability_checked
    source = CanonicalModel.model_validate(mechanism())
    model = compile_model(
        source, CompileRequest(revision_id=UUID(int=2301), revision_hash=content_hash(source))
    ).model
    assert model is not None
    from fea_backend.solvers.native.kernel import solve

    with pytest.raises(BackendError) as error:
        solve(model)
    assert error.value.code in {"NUMERICAL_INSTABILITY", "NUMERICAL_ILL_CONDITIONED"}


def test_unimplemented_shell_dofs_are_unknown_and_not_zero():
    r = check(unsupported_surface())
    joint = next(n for n in r.node_connections if n.node_id == "b")
    assert r.complete and not r.validation.compilation_ready
    assert joint.active_dofs is None and joint.shared_dofs is None
    assert joint.known_active_dofs == ("UX", "UY", "UZ", "RX", "RY", "RZ")
    assert next(a for a in joint.attachments if a.family == "surface3d").active_dofs is None
    p = next(p for p in r.catalog.profiles if p.profile_id == joint.profile_id)
    assert not p.candidate_rule_ids and not p.analysis_enabled_by_profile


@pytest.mark.parametrize("family", ["equal", "diaphragm", "body"])
def test_explicit_mpc_references_and_correct_slave_rotation_semantics(family):
    from fea_backend.solvers.native.body_verification import benchmark_request as body
    from fea_backend.solvers.native.diaphragm_verification import benchmark_request as diaphragm
    from fea_backend.solvers.native.equal_verification import benchmark_model as equal

    if family == "equal":
        m = equal()
        settings = dict(compiler=dict(constraint_policy="equal_2d"))
    else:
        req = (body if family == "body" else diaphragm)()
        m = req.model.model_dump(mode="json")
        settings = dict(compiler=req.compiler.model_dump(mode="json"))
    r = check(m, **settings)
    group = r.mpc_connections[0]
    assert not group.reference_inferred
    if family == "equal":
        assert group.reference_node_id is None
    else:
        assert group.reference_node_id == "r" and group.active_reference_dofs == ("UX", "UY", "RZ")
    p = next(p for p in r.catalog.profiles if p.profile_id == group.profile_id)
    assert ("independent" in p.rotation_relation) == (family == "diaphragm")


def test_canonical_source_order_produces_same_report_hash():
    m = frame_truss()
    other = copy.deepcopy(m)
    for key in ("nodes", "elements", "sections", "supports"):
        other[key].reverse()
    assert check(m) == check(other)


@pytest.mark.parametrize("setting", [dict(maximum_items=1), dict(maximum_work=1)])
def test_inspection_never_silently_truncates(setting):
    with pytest.raises(BackendError) as error:
        check(frame_truss(), **setting)
    assert error.value.code == "CONNECTION_RESOURCE_LIMIT"


@pytest.mark.parametrize("damage", ["reference", "coordinate"])
def test_invalid_source_report_does_not_claim_complete_geometry(damage):
    m = frame_truss()
    if damage == "reference":
        m["elements"][0]["node_ids"][1] = "missing"
    else:
        m["nodes"][1]["coordinates"][0] = 1e160
    r = check(m)
    assert not r.complete and not r.coincidence_checked and not r.node_connections
    assert not r.validation.compilation_ready


@pytest.fixture(scope="module")
def registry():
    value = production_registry(
        (
            "native-2d",
            "native-plane-2d",
            "native-3d",
            "native-equal-2d",
            "native-diaphragm-2d",
            "native-body-2d",
        )
    )
    assert len(value.available()) == 6, value.excluded
    return value


def test_profiles_reference_actual_verified_whole_model_rules(registry):
    rules = {
        rule.rule_id
        for adapter in registry.available()
        for rule in adapter.capabilities.verified_rules
    }
    for profile in connection_capabilities().profiles:
        assert set(profile.candidate_rule_ids) <= rules
        assert not profile.analysis_enabled_by_profile and profile.whole_model_rule_required


def solved(registry, document, engine):
    canonical = CanonicalModel.model_validate(document)
    rev = UUID(int=2301)
    requested = PlanInput.model_validate(
        dict(
            analysis=dict(
                kind="linear_static",
                case_ids=["c"],
                output_fields=[
                    "nodal_translation",
                    "nodal_rotation",
                    "support_force",
                    "support_moment",
                    "member_force",
                    "member_displacement",
                ]
                + (["plane_stress"] if engine == "native-plane-2d" else []),
                wall_time_seconds=60,
                memory_mib=256,
            ),
            solver=dict(allowed_engines=[engine]),
            settings=dict(postprocessing={}),
        )
    )
    plan = (
        Planner(registry)
        .preview(canonical, rev, content_hash(canonical), requested, ResourceLimits())
        .plan
    )
    assert plan is not None
    model = compile_model(
        canonical,
        CompileRequest(
            revision_id=rev,
            revision_hash=content_hash(canonical),
            settings=plan.execution.settings.compiler,
        ),
    ).model
    adapter = require_frozen_adapter(plan, model, registry).adapter
    raw = adapter.solve(adapter.prepare(model, plan), UUID(int=2302))
    manifest = ResultManifest(
        result_id=UUID(int=2303),
        revision_id=rev,
        plan_id=plan.plan_id,
        attempt_id=raw.attempt_id,
        engine=engine,
        engine_version=plan.solver.engine_version,
        adapter_version=plan.solver.adapter_version,
        artifacts=(),
    )
    return adapter.normalize_results(raw, manifest, model=model, plan=plan)


@pytest.mark.parametrize("name,document,engine,expected,members", list(benchmarks()))
def test_actual_load_transfer_matches_independent_hand_references(
    registry, name, document, engine, expected, members
):
    r = check(document)
    assert r.complete
    bundle = solved(registry, document, engine)
    assert bundle.quality == "passed"
    for node, dof, value in expected:
        field = "nodal_rotation" if dof == "RZ" else "nodal_translation"
        row = next(f for f in bundle.fields if f.entity_id == node and f.field == field)
        assert row.components[2 if dof == "RZ" else 0 if dof == "UX" else 1] == pytest.approx(
            value, rel=1e-10, abs=1e-12
        )
    for member, value in members:
        rows = [f for f in bundle.fields if f.entity_id == member and f.field == "member_force"]
        assert rows and all(
            row.components[0] == pytest.approx(value, rel=1e-10, abs=1e-10) for row in rows
        )
    if "plane-axial" in name:
        assert all(
            row.components[0] == pytest.approx(150)
            for row in bundle.fields
            if row.field == "plane_stress"
        )


def test_cli_scope_strict_json_and_actual_source_report(tmp_path, capsys):
    from fea_backend.cli import main

    assert main(["connection-capabilities"]) == 0
    caps = json.loads(capsys.readouterr().out)
    assert not caps["production_enabled_by_report"]
    path = tmp_path / "request.json"
    path.write_text(json.dumps(dict(model=frame_truss())), encoding="utf-8")
    assert main(["connection-check", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["complete"]
    path.write_text('{"model":{},"model":{}}', encoding="utf-8")
    assert main(["connection-check", str(path)]) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "DUPLICATE_JSON_KEY"


def test_candidate_pair_tolerance_never_changes_source_connectivity():
    m = coincident()
    next(n for n in m["nodes"] if n["id"] == "a2")["coordinates"][0] = 1e-10
    next(n for n in m["nodes"] if n["id"] == "b2")["coordinates"][0] += 2e-9
    report = check(m)
    assert len(report.coincident_pairs) == 1 and report.coincident_pairs[0].node_ids == ("a", "a2")
    assert not report.node_connections


def test_dense_coincident_scan_has_explicit_work_limit():
    m = coincident()
    m["nodes"] += [dict(id="unused" + str(i), coordinates=[0, 0, 0]) for i in range(30)]
    with pytest.raises(BackendError) as error:
        check(m, maximum_work=100)
    assert error.value.code == "CONNECTION_RESOURCE_LIMIT"


def test_missing_rigid_reference_dofs_are_not_invented_in_report():
    m = frame_truss()
    m["elements"] = [m["elements"][1]]
    m["supports"][0]["fixed_dofs"] = ["UX", "UY"]
    m["constraints"] = [
        dict(
            id="body",
            kind="Body",
            node_ids=["a", "b"],
            dofs=["UX", "UY", "RZ"],
            body=dict(reference_node_id="a"),
        )
    ]
    r = check(m, compiler=dict(constraint_policy="body_rigid_2d"))
    c = r.mpc_connections[0]
    assert c.required_reference_dofs == ("UX", "UY", "RZ") and c.active_reference_dofs == (
        "UX",
        "UY",
    )
    assert not r.validation.compilation_ready


def test_report_contains_original_support_and_release_declarations():
    m = frame_truss()
    m["elements"][0]["releases_j"] = ["RZ"]
    r = check(m)
    joint = next(n for n in r.node_connections if n.node_id == "b")
    assert joint.shared_dofs == ("UX", "UY") and joint.active_dofs == ("UX", "UY", "RZ")
    assert next(a for a in joint.attachments if a.element_id == "frame").released_local_dofs == (
        "RZ",
    )
    assert next(n for n in r.node_connections if n.node_id == "a").declared_fixed_dofs == (
        "UX",
        "UY",
        "RZ",
    )
