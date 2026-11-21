import json
from xml.etree import ElementTree

import pytest

from scripts.check_release import ORDINARY, build_report, check_junit


def report(path, names, *, failure=None):
    root = ElementTree.Element("testsuite", tests=str(len(names)))
    for name in names:
        case = ElementTree.SubElement(
            root, "testcase", name=name, classname="test-only-evidence-check"
        )
        if failure:
            ElementTree.SubElement(case, failure)
    ElementTree.ElementTree(root).write(path)
    return path


@pytest.mark.parametrize("failure", ["failure", "error", "skipped"])
def test_release_gate_rejects_failed_skipped_or_empty_evidence(tmp_path, failure):
    path = report(tmp_path / "report.xml", ["test_x"], failure=failure)
    with pytest.raises(ValueError):
        check_junit(path, {})
    report(path, [])
    with pytest.raises(ValueError):
        check_junit(path, {})


def test_release_gate_rejects_missing_required_cases_and_inconsistent_totals(tmp_path):
    path = report(tmp_path / "report.xml", ["test_x"])
    with pytest.raises(ValueError):
        check_junit(path, {"security": {"test_y"}})
    path.write_text('<testsuite tests="2"><testcase name="test_x"/></testsuite>')
    with pytest.raises(ValueError):
        check_junit(path, {})


def test_component_success_never_opens_full_g1(tmp_path):
    # Synthetic XML tests the gate parser only; it proves no numerical capability.
    names = sorted(set.union(*ORDINARY.values()))
    path = report(tmp_path / "report.xml", names)
    value = build_report(ordinary=path)
    assert value["g1_release_allowed"] is False and value["unverified_g1"]
    assert value["checks"]["ordinary"]["tests"] == len(names)
    assert "password" not in json.dumps(value)


def test_no_evidence_never_passes_release_check():
    with pytest.raises(ValueError):
        build_report()
