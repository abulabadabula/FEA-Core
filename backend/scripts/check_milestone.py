"""Bind a declared Windows static milestone to actual current, unmerged evidence.

This operator checker never starts services or grants full G1/deployment approval.
Synthetic parser tests establish checker behavior only, not FEA capability.
"""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

from scripts.check_release import PENDING_G1, check_junit

ROOT = Path(__file__).resolve().parents[2]
ENGINES = frozenset(
    {"native-2d", "native-3d", "native-plane-2d", "native-shell-3d", "native-connected-3d"}
)
GATES = frozenset({"G1-N", "G1-D", "G1-S", "G1-L", "G1-U", "G1-R", "G2-static"})
COMMON_GATES = GATES - {"G2-static"}
ADVANCED = {
    "S2-Windows-local-modal-history": {
        "analyses": ["modal", "modal_history"],
        "engines": ["native-modal-3d"],
        "gate": "G3-modal-history",
        "browser_labels": {"history"},
        "disabled": {
            "spectrum",
            "expanded_capacity",
            "adaptive_dt",
            "multi_support",
            "missing_mass",
        },
        "modules": {
            "G1-N": ["numerical/native3d/test_history_qualification"],
            "G1-D": ["integration/db/test_r15_history"],
            "G1-S": ["integration/db/test_r15_failures"],
            "G1-L": ["integration/db/test_history_installed_restore"],
            "G1-R": ["integration/db/test_history_installed_restore"],
            "G1-U": ["integration/db/test_r15_browser"],
            "G3-modal-history": ["integration/db/test_r15_history"],
        },
    },
    "S3-Windows-local-selected-nonlinear": {
        "analyses": ["p_delta", "unilateral_axial", "material_static", "direct_history"],
        "engines": ["native-connected-3d"],
        "gate": "G3-selected-nonlinear",
        "browser_labels": {"pdelta", "axial", "hinge", "layers", "direct"},
        "disabled": {"dynamic_j2", "geometry_material_coupling", "rc", "large_rotation"},
        "modules": {
            "G1-N": [
                "numerical/native3d/test_" + name + "_qualification"
                for name in ("unilateral", "hinge", "layered", "direct")
            ],
            "G1-D": ["integration/db/test_result_not_ready"],
            "G1-S": [
                "integration/db/test_" + name
                for name in (
                    "r16_limits",
                    "r17_limits",
                    "r18_limits",
                    "r19_revocation",
                    "r20_limits",
                )
            ],
            "G1-L": ["integration/db/test_s3_installed_restore"],
            "G1-R": ["integration/db/test_s3_installed_restore"],
            "G1-U": [f"integration/db/test_r{step}_browser" for step in range(16, 21)],
            "G3-selected-nonlinear": [
                "integration/db/test_" + name
                for name in (
                    "r16_refusals",
                    "r17_axial",
                    "r18_material_static",
                    "r19_layers",
                    "r20_direct",
                )
            ],
        },
    },
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def local(root, name):
    path = Path(name)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("Evidence path must be workspace relative")
    resolved = (root / path).resolve(strict=True)
    if not resolved.is_relative_to(root.resolve()) or not resolved.is_file():
        raise ValueError("Evidence must remain inside workspace")
    return resolved


def verify_profile(value):
    if value.get("version") == "fea-milestone-profile/2":
        expected = ADVANCED.get(value.get("milestone"))
        if expected is None:
            raise ValueError("Undeclared advanced milestone")
        if (
            value["platform"] != "win32"
            or value["deployment"] != "local"
            or value["analyses"] != expected["analyses"]
            or value["engines"] != expected["engines"]
            or set(value["required_nodes"]) != COMMON_GATES | {expected["gate"]}
            or any(
                not nodes or len(nodes) != len(set(nodes))
                for nodes in value["required_nodes"].values()
            )
            or set(value["browser_receipts"]) != expected["browser_labels"]
            or not expected["disabled"] <= set(value["disabled_features"])
            or not value["excluded"]
            or not value["limits"]
            or set(value["scope"]) != set(expected["analyses"])
            or any(
                set(scope) != {"geometry", "material", "loads", "outputs", "scale"}
                or any(not isinstance(v, str) or not v.strip() for v in scope.values())
                for scope in value["scope"].values()
            )
        ):
            raise ValueError("Undeclared or unsupported advanced scope")
        for gate, modules in expected["modules"].items():
            declared = {node.partition("::")[0] for node in value["required_nodes"][gate]}
            if not {"tests/" + module + ".py" for module in modules} <= declared:
                raise ValueError("Required advanced domain coverage missing")
        return
    if (
        value["version"] != "fea-milestone-profile/1"
        or value["milestone"] != "S1-Windows-local-static"
        or value["platform"] != "win32"
        or value["deployment"] != "local"
        or value["analyses"] != ["linear_static"]
        or not value["engines"]
        or not set(value["engines"]) <= ENGINES
        or len(set(value["engines"])) != len(value["engines"])
        or set(value["required_nodes"]) != GATES
        or any(not nodes for nodes in value["required_nodes"].values())
        or not value["limits"]
        or not value["excluded"]
    ):
        raise ValueError("Undeclared or unsupported milestone scope")


def verify_native(value, sources, lock, *, collection=False):
    if (
        value["profile"] != "native-only"
        or value["platform"] != "win32"
        or value["exit_code"] != 0
        or not value["native_policy_gate_passed"]
        or not value["frozen_source"]
        or value["vendor_modules_imported"]
        or value["collection_errors"]
        or value["source_sha256"] != sources
        or value["source_sha256_at_end"] != sources
        or value["lock_sha256"] != lock
        or not value["selected"]
        or len(value["selected"]) != len(set(value["selected"]))
    ):
        raise ValueError("Native source/policy/selection differs")
    if not collection and (
        value["not_run"]
        or set(value["outcomes"]) != set(value["selected"])
        or set(value["outcomes"].values()) != {"passed"}
        or value["totals"] != dict(passed=len(value["selected"]), failed=0, error=0, skipped=0)
    ):
        raise ValueError("Incomplete native execution")


def verify_run(root, spec, sources, lock):
    xml_path, native_path, runner_path = (
        local(root, spec[name]) for name in ("junit", "native", "runner")
    )
    junit = check_junit(xml_path, {})
    native, runner = read(native_path), read(runner_path)
    verify_native(native, sources, lock)
    xml_names = Counter(
        item.attrib["name"] for item in ElementTree.parse(xml_path).iter("testcase")
    )
    # Separators inside parameter IDs are data, including the deliberately invalid
    # DB selectors tested by the ordinary suite. Class qualifiers precede '['.
    native_names = Counter(
        head.rsplit("::", 1)[-1] + bracket + parameters
        for node in native["selected"]
        for head, bracket, parameters in (node.partition("["),)
    )
    if xml_names != native_names or junit["tests"] != len(native["selected"]):
        raise ValueError("JUnit and native selection differ")
    if runner["exit_code"] != 0 or runner["timed_out"]:
        raise ValueError("Failed runner is never merged into a passing profile")
    if spec["kind"] == "postgres":
        if (
            not runner["stopped_after_tests"]
            or runner["database_data_retained"]
            or runner["database_data_cleanup"] != "removed_after_success"
            or runner["selected_test_paths"] != spec["targets"]
            or not native["optional_suites_enabled"]["postgres"]
        ):
            raise ValueError("Database ownership/cleanup/selection incomplete")
    elif spec["kind"] != "ordinary":
        raise ValueError("Unknown execution kind")
    return native, dict(**junit, native_sha256=sha(native_path), runner_sha256=sha(runner_path))


def build_report(evidence, *, root=ROOT):
    profile = read(evidence / "profile.json")
    verify_profile(profile)
    inputs = read(evidence / "frozen-inputs.json")
    for entries in inputs.values():
        for name, expected in entries.items():
            if sha(local(root, name)) != expected:
                raise ValueError("Frozen input changed")
    actual_sources = {
        p.relative_to(root).as_posix(): sha(p) for p in (root / "backend/src").rglob("*.py")
    }
    if actual_sources != inputs["backend"]:
        raise ValueError("Application inventory differs")
    sources = {name.removeprefix("backend/"): value for name, value in actual_sources.items()}
    lock = inputs["locks"]["backend/uv.lock"]
    collection = read(evidence / "collection-native.json")
    verify_native(collection, sources, lock, collection=True)
    runs, executed, ordinary_count = {}, set(), 0
    specifications = read(evidence / "runs.json")
    if set(specifications) != set(profile["required_profiles"]):
        raise ValueError("Required execution profiles missing")
    for label, spec in specifications.items():
        native, runs[label] = verify_run(root, spec, sources, lock)
        if spec["kind"] == "ordinary":
            ordinary_count += 1
            if set(native["selected"]) != set(collection["selected"]):
                raise ValueError("Complete ordinary collection was not executed")
            if native["optional_suites_enabled"] != dict(postgres=False, browser=False):
                raise ValueError("Ordinary and optional profiles must remain explicit")
        executed.update(native["selected"])
    if ordinary_count != 1:
        raise ValueError("Exactly one complete ordinary run required")
    missing = {
        gate: sorted(set(nodes) - executed)
        for gate, nodes in profile["required_nodes"].items()
        if set(nodes) - executed
    }
    if missing:
        raise ValueError("Required milestone coverage missing")
    installed = read(evidence / "dependencies-installed.json")
    if (
        installed["status"] != "passed"
        or not installed["isolated"]
        or not installed["source_and_wheel_bytes_equal"]
        or installed["source_sha256"] != sources
        or installed["vendor_modules_imported"]
        or {"pytest", "ruff", "mypy", "pynitefea", "pynite", "femaster"}
        & set(installed["distributions"])
    ):
        raise ValueError("Installed artifact differs or contains excluded dependencies")
    wheel = local(root, profile["wheel"])
    if sha(wheel) != installed["wheel_sha256"]:
        raise ValueError("Wheel checksum differs")
    package = Path(installed["package_directory"])
    if package.resolve() == (root / "backend/src/fea_backend").resolve():
        raise ValueError("Editable source is not installed evidence")
    for relative, expected in sources.items():
        if sha(package / relative.removeprefix("src/fea_backend/")) != expected:
            raise ValueError("Installed source bytes changed")
    frontend = read(evidence / "frontend-runner.json")
    if (
        frontend["exit_code"] != 0
        or frontend["tests"] != frontend["passed"]
        or frontend["passed"] < 128
    ):
        raise ValueError("Frontend checks/build incomplete")
    if frontend["log_sha256"] != sha(local(root, frontend["log"])) or not frontend["build_passed"]:
        raise ValueError("Frontend evidence differs")
    browser_hashes = {}
    for label, name in profile["browser_receipts"].items():
        path = local(root, name)
        browser = read(path)
        if browser["status"] != "passed" or browser["external"] or browser["pageErrors"]:
            raise ValueError("Browser capability did not pass")
        browser_hashes[label] = sha(path)
    if not browser_hashes:
        raise ValueError("Real browser evidence required")
    return dict(
        version="fea-milestone-evidence/1",
        milestone=profile["milestone"],
        status="READY_FOR_REVIEW",
        platform="win32",
        deployment="local",
        runs=runs,
        profile_sha256=sha(evidence / "profile.json"),
        inputs_sha256=sha(evidence / "frozen-inputs.json"),
        passed_gates=sorted(profile["required_nodes"]),
        browser_sha256=browser_hashes,
        full_g1_release_allowed=False,
        g1_l_overall="PARTIAL",
        g1_r_overall="PARTIAL",
        selected_g2="static subsets only"
        if profile["version"] == "fea-milestone-profile/1"
        else "inherited prerequisites; no expanded capacity claim",
        g3="NOT_SELECTED"
        if profile["version"] == "fea-milestone-profile/1"
        else ADVANCED[profile["milestone"]]["gate"],
        unverified_g1=PENDING_G1,
        exclusions=profile["excluded"],
        numerical_and_resource_limits_changed=False,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--require-g1", action="store_true")
    args = parser.parse_args()
    try:
        value = build_report(args.evidence)
        args.output.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError, ElementTree.ParseError):
        print(json.dumps(dict(code="MILESTONE_EVIDENCE_INVALID", full_g1_release_allowed=False)))
        return 2
    print(json.dumps(dict(status=value["status"], full_g1_release_allowed=False)))
    return 2 if args.require_g1 else 0


if __name__ == "__main__":
    raise SystemExit(main())
