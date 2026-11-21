"""Bind existing current evidence to a separate spectrum declaration and review files."""

import json
import shutil

from scripts import check_milestone as base
from scripts.check_spectrum_milestone import MILESTONE, SPECTRUM

ROOT = base.ROOT
R30 = ROOT / "backend/examples/native-completion/R30"
R14 = ROOT / "backend/examples/native-completion/R14"
EVIDENCE = R30 / "S2-spectrum-Windows-local-2026-11-16"
RESTORE = R30 / "spectrum-restore-2026-11-16-a"


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def relative(path):
    return path.relative_to(ROOT).as_posix()


def main():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    old = R30 / "S2-Windows-local-2026-11-16"
    frozen = base.read(old / "frozen-inputs.json")
    # Verify existing inputs first; new tools/PG tests cannot excuse drift in old inputs.
    for entries in frozen.values():
        for name, expected in entries.items():
            assert base.sha(base.local(ROOT, name)) == expected, name
    sources = {name.removeprefix("backend/"): digest for name, digest in frozen["backend"].items()}
    runs = {"ordinary": base.read(old / "runs.json")["ordinary"]}
    nodes = {}
    groups = [
        (label, R14 / label)
        for label in (
            "qualification-2026-11-16-c",
            "api-2026-11-16-a",
            "waiting-2026-11-16-a",
            "csv-2026-11-16-a",
            "installed-2026-11-16-a",
            "browser-map-2026-11-16-a",
            "browser-wait-2026-11-16-a",
            "browser-csv-2026-11-16-a",
        )
    ] + [("spectrum-restore", RESTORE)]
    for label, directory in groups:
        receipt = base.read(directory / "acceptance.json")
        spec = dict(
            kind="postgres",
            targets=receipt["selected_test_paths"],
            junit=relative(directory / "junit.xml"),
            native=relative(directory / "native-profile.json"),
            runner=relative(directory / "acceptance.json"),
        )
        report, _ = base.verify_run(ROOT, spec, sources, frozen["locks"]["backend/uv.lock"])
        runs[label] = spec
        nodes[label] = report["selected"]
    ordinary = base.read(base.local(ROOT, runs["ordinary"]["native"]))
    collection = base.read(EVIDENCE / "collection-native.json")
    assert set(collection["selected"]) == set(ordinary["selected"])
    assert len(collection["selected"]) == 2814
    all_nodes = set(ordinary["selected"]).union(*(set(v) for v in nodes.values()))
    required = {
        gate: sorted(
            node
            for node in all_nodes
            if node.partition("::")[0] in {"tests/" + m + ".py" for m in modules}
        )
        for gate, modules in SPECTRUM["modules"].items()
    }
    common = dict(
        geometry="Frozen 3m spatial EB cantilever, original DOFs and explicit constraints",
        material="Linear elastic E/G with explicit section properties",
        scale="Small synthetic fixtures; API ceilings are not engineering capacity",
    )
    profile = dict(
        version="fea-milestone-profile/2",
        milestone=MILESTONE,
        platform="win32",
        deployment="local",
        analyses=SPECTRUM["analyses"],
        engines=SPECTRUM["engines"],
        required_nodes=required,
        scope={
            "modal": dict(
                **common,
                loads="Explicit frozen nodal mass; three saved modes",
                outputs="Typed modal summary/context and protected frozen dependency",
            ),
            "response_spectrum": dict(
                **common,
                loads="Frozen pseudo-acceleration functions, scale_m_s2, damping, "
                "directions, coverage and extrapolation; native SRSS/CQC",
                outputs="Unsigned nonsimultaneous scalar peaks, protected JSON/CSV and "
                "undeformed nodal-sample map; no signed static/vector substitution",
            ),
        },
        limits={
            "resources": "Unchanged per-job limits; real wall3s/memory32MiB refusal",
            "map": "UX/UY/UZ sampled nodal translation; bounded frozen geometry/pages",
            "qualification": "Windows/local only; no capacity/SLA or clean-VM claim",
        },
        disabled_features=sorted(SPECTRUM["disabled"] | {"filled_contours"}),
        excluded=[
            "Missing-mass correction,100/30,code spectra,static-spectrum envelopes,"
            "wall-pier spectra",
            "Filled contours, expanded capacity, Linux/cloud/clean VM and deployment",
            "Unselected nonlinear physics and asynchronous domain reports",
            "Full original G1 and user acceptance",
        ],
        required_profiles=list(runs),
        browser_receipts={
            mode: relative(R14 / ("browser-" + mode + "-2026-11-16-a") / "browser-spectrum.json")
            for mode in ("map", "wait", "csv")
        },
        wheel=base.read(old / "profile.json")["wheel"],
        component_manifest=relative(R14 / "current-qualification-2026-11-16.json"),
        restore_receipt=relative(RESTORE / "r14-replay/installed-restore.json"),
    )
    # Preserve old snapshots; the new declaration records all additional evidence inputs.
    frozen["spectrum_release"] = {}
    paths = [
        ROOT / "backend/scripts" / name
        for name in (
            "check_spectrum_milestone.py",
            "prepare_spectrum_release.py",
            "finalize_spectrum_release.py",
            "qualify_spectrum_release_restore.py",
            "operator_checks/test_spectrum_milestone_gate.py",
            "qualify_r14_groups.py",
            "qualify_r14_current_worker.py",
            "bind_r14_reused_evidence.py",
        )
    ]
    paths += [
        ROOT / "backend/tests/integration/db" / name
        for name in (
            "test_spectrum_release_restore.py",
            "test_r14_current_installed.py",
            "test_r14_qualification.py",
        )
    ]
    paths += [
        base.local(ROOT, profile["component_manifest"]),
        base.local(ROOT, profile["restore_receipt"]),
    ]
    operator = R30 / "spectrum-operator-checks-2026-11-16"
    checked = base.read(operator / "native-profile.json")
    assert checked["totals"] == dict(passed=9, failed=0, error=0, skipped=0)
    assert checked["native_policy_gate_passed"] and not checked["vendor_modules_imported"]
    paths += [operator / "native-profile.json", operator / "junit.xml"]
    for path in paths:
        frozen["spectrum_release"][relative(path)] = base.sha(path)
    for name in ("dependencies-installed.json", "frontend-runner.json"):
        shutil.copy2(old / name, EVIDENCE / name)
    write(EVIDENCE / "profile.json", profile)
    write(EVIDENCE / "runs.json", runs)
    write(EVIDENCE / "frozen-inputs.json", frozen)
    write(EVIDENCE / "pending-runs.json", [])
    write(
        EVIDENCE / "scope-summary.json",
        dict(
            numerical_nodes=len(required["G1-N"]),
            postgres_cases=len(set().union(*map(set, nodes.values()))),
            postgres_profiles=len(groups),
            ordinary_reused=2814,
            frontend_reused=225,
            application_changed=False,
            historical_declarations_changed=False,
        ),
    )
    print(
        json.dumps(
            dict(
                status="DECLARED",
                postgres_cases=17,
                profiles=9,
                ordinary_collection_matches_existing_execution=True,
            )
        )
    )


if __name__ == "__main__":
    main()
