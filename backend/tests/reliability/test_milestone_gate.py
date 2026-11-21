"""Synthetic parser boundary checks; these fixtures certify no FEA/runtime capability."""

import json
from copy import deepcopy
from xml.etree import ElementTree

import pytest

from scripts.check_milestone import (
    ADVANCED,
    COMMON_GATES,
    GATES,
    local,
    verify_native,
    verify_profile,
    verify_run,
)


def scope():
    return dict(
        version="fea-milestone-profile/1",
        milestone="S1-Windows-local-static",
        platform="win32",
        deployment="local",
        analyses=["linear_static"],
        engines=["native-2d"],
        required_nodes={gate: ["test_x"] for gate in GATES},
        limits={"scale": "synthetic only"},
        excluded=["other platforms"],
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("platform", "linux"),
        ("deployment", "cloud"),
        ("analyses", ["modal"]),
        ("engines", ["foreign-solver"]),
        ("engines", ["native-2d", "native-2d"]),
        ("required_nodes", {}),
        ("excluded", []),
    ],
)
def test_milestone_scope_refuses_unsupported_or_undeclared_claims(field, value):
    profile = scope()
    verify_profile(profile)
    profile[field] = value
    with pytest.raises(ValueError):
        verify_profile(profile)


def test_milestone_paths_cannot_escape_workspace(tmp_path):
    (tmp_path / "evidence").write_text("local")
    assert local(tmp_path, "evidence") == tmp_path / "evidence"
    for name in ("../evidence", str((tmp_path / "evidence").absolute())):
        with pytest.raises(ValueError):
            local(tmp_path, name)


def native():
    return dict(
        profile="native-only",
        platform="win32",
        exit_code=0,
        native_policy_gate_passed=True,
        frozen_source=True,
        vendor_modules_imported=[],
        collection_errors=[],
        source_sha256={},
        source_sha256_at_end={},
        lock_sha256="lock",
        selected=["tests/example.py::test_x"],
        outcomes={"tests/example.py::test_x": "passed"},
        not_run=[],
        totals=dict(passed=1, failed=0, error=0, skipped=0),
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("frozen_source", False),
        ("source_sha256_at_end", {"changed": "hash"}),
        ("not_run", ["test_x"]),
        ("outcomes", {}),
        ("selected", []),
    ],
)
def test_milestone_rejects_stale_or_partial_native_execution(field, value):
    report = native()
    verify_native(report, {}, "lock")
    report[field] = value
    with pytest.raises(ValueError):
        verify_native(report, {}, "lock")


def test_milestone_rejects_junit_native_mismatch_and_failed_runner(tmp_path):
    (tmp_path / "report.xml").write_text(
        '<testsuite tests="1"><testcase name="test_y"/></testsuite>'
    )
    (tmp_path / "native.json").write_text(json.dumps(native()))
    (tmp_path / "runner.json").write_text(json.dumps(dict(exit_code=0, timed_out=False)))
    spec = dict(junit="report.xml", native="native.json", runner="runner.json", kind="ordinary")
    with pytest.raises(ValueError, match="selection differ"):
        verify_run(tmp_path, spec, {}, "lock")
    (tmp_path / "report.xml").write_text(
        '<testsuite tests="1"><testcase name="test_x"/></testsuite>'
    )
    (tmp_path / "runner.json").write_text(json.dumps(dict(exit_code=1, timed_out=False)))
    with pytest.raises(ValueError, match="Failed runner"):
        verify_run(tmp_path, spec, {}, "lock")


@pytest.mark.parametrize("qualified", ["test_x", "TestGroup::test_x"])
def test_milestone_preserves_parameter_colons_and_class_qualifiers(tmp_path, qualified):
    # Only evidence parsing is synthetic; no runtime/FEA capability is asserted.
    node = "tests/example.py::" + qualified + "[path::detail]"
    report = native()
    report["selected"] = [node]
    report["outcomes"] = {node: "passed"}
    suite = ElementTree.Element("testsuite", tests="1")
    ElementTree.SubElement(suite, "testcase", name="test_x[path::detail]")
    ElementTree.ElementTree(suite).write(tmp_path / "report.xml")
    (tmp_path / "native.json").write_text(json.dumps(report))
    (tmp_path / "runner.json").write_text(json.dumps(dict(exit_code=0, timed_out=False)))
    spec = dict(junit="report.xml", native="native.json", runner="runner.json", kind="ordinary")
    observed, summary = verify_run(tmp_path, spec, {}, "lock")
    assert observed["selected"] == [node] and summary["tests"] == 1


def advanced_scope(name):
    expected = ADVANCED[name]
    return dict(
        version="fea-milestone-profile/2",
        milestone=name,
        platform="win32",
        deployment="local",
        analyses=expected["analyses"],
        engines=expected["engines"],
        required_nodes={
            gate: ["tests/" + module + ".py::test_x" for module in modules]
            for gate, modules in expected["modules"].items()
        },
        browser_receipts={label: "browser.json" for label in expected["browser_labels"]},
        disabled_features=sorted(expected["disabled"]),
        excluded=["unqualified platforms"],
        limits={"scale": "bounded synthetic fixtures"},
        scope={
            analysis: dict(
                geometry="bounded",
                material="declared",
                loads="synthetic",
                outputs="typed",
                scale="small",
            )
            for analysis in expected["analyses"]
        },
    )


@pytest.mark.parametrize("name", sorted(ADVANCED))
@pytest.mark.parametrize(
    "fault", [None, "domain", "browser", "disabled", "scope", "gate", "engine", "platform"]
)
def test_advanced_milestone_scope_requires_domain_lifecycle_and_browser_coverage(name, fault):
    profile = deepcopy(advanced_scope(name))
    verify_profile(profile)
    if fault is None:
        assert set(profile["required_nodes"]) == COMMON_GATES | {ADVANCED[name]["gate"]}
        return
    if fault == "domain":
        profile["required_nodes"]["G1-L"] = ["tests/other.py::test_x"]
    if fault == "browser":
        profile["browser_receipts"].pop(next(iter(profile["browser_receipts"])))
    if fault == "disabled":
        profile["disabled_features"] = []
    if fault == "scope":
        profile["scope"][profile["analyses"][0]]["geometry"] = ""
    if fault == "gate":
        profile["required_nodes"].pop(ADVANCED[name]["gate"])
    if fault == "engine":
        profile["engines"] = ["foreign-solver"]
    if fault == "platform":
        profile["platform"] = "linux"
    with pytest.raises(ValueError):
        verify_profile(profile)
