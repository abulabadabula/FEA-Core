"""Separate spectrum release gate; preserve the historical S1/S2/S3 checker."""

import argparse
import json
from contextlib import contextmanager
from pathlib import Path
from xml.etree import ElementTree

from scripts import check_milestone as base

MILESTONE = "S2-Windows-local-modal-spectrum"
SPECTRUM = dict(
    analyses=["modal", "response_spectrum"],
    engines=["native-modal-3d"],
    gate="G3-response-spectrum",
    browser_labels={"map", "wait", "csv"},
    disabled={
        "missing_mass",
        "100_30",
        "code_spectra",
        "static_spectrum_envelopes",
        "wall_pier_spectrum",
        "expanded_capacity",
        "linux",
        "cloud",
        "deployment",
    },
    modules={
        "G1-N": ["numerical/native3d/test_spectrum_quality"],
        "G1-D": ["integration/db/test_r14_" + suffix for suffix in ("api", "waiting", "csv")],
        "G1-S": ["integration/db/test_r14_qualification"],
        "G1-L": [
            "integration/db/test_r14_current_installed",
            "integration/db/test_spectrum_release_restore",
        ],
        "G1-R": ["integration/db/test_spectrum_release_restore"],
        "G1-U": ["integration/db/test_r14_browser"],
        "G3-response-spectrum": ["integration/db/test_r14_api", "integration/db/test_r14_csv"],
    },
)


@contextmanager
def selected_scope():
    """Extend validation in this operator process, restoring the original registry."""
    original = base.ADVANCED
    try:
        base.ADVANCED = {**original, MILESTONE: SPECTRUM}
        yield
    finally:
        base.ADVANCED = original


def verify_profile(value):
    if value.get("milestone") != MILESTONE:
        raise ValueError("Only the separate spectrum declaration is selected")
    with selected_scope():
        base.verify_profile(value)


def verify_restore(value):
    facts = (
        "old_credentials_rejected",
        "peaks_exact",
        "csv_metadata_exact",
        "queued_dependency_cancelled_without_attempt",
        "reservation_refunded",
        "archive_unchanged",
    )
    if (
        value["status"] != "passed"
        or value["vendor_modules_imported"]
        or not all(value[name] is True for name in facts)
        or value["schema_revision"] != "0027_material_static_diagnostics"
        or value["audit"]["source_count"] != 386
        or value["audit"]["audited_files"] != 416
        or len(value["audit"]["distributions"]) != 34
    ):
        raise ValueError("Current installed spectrum restore is incomplete")


def build_report(evidence, *, root=base.ROOT):
    profile = base.read(evidence / "profile.json")
    verify_profile(profile)
    with selected_scope():
        report = base.build_report(evidence, root=root)
    restored = base.read(base.local(root, profile["restore_receipt"]))
    verify_restore(restored)
    component = base.read(base.local(root, profile["component_manifest"]))
    if component["status"] != "READY_FOR_REVIEW" or component["current_postgres_cases"] != 16:
        raise ValueError("R14 component qualification is incomplete")
    for field in ("runtime_source_hash", "wheel_checksum", "files_sha256"):
        if restored["audit"][field] != component["installed_audit"][field]:
            raise ValueError("Restored and component installed runtimes differ")
    for name, expected in component["checksums"].items():
        if base.sha(base.local(root, name)) != expected:
            raise ValueError("R14 component evidence changed")
    for label, name in profile["browser_receipts"].items():
        browser = base.read(base.local(root, name))
        facts = {
            "map": ("statisticalMap", "mapProbe", "editClearsMap"),
            "wait": ("waitingRecovered", "waitingCancelled", "waitingBeforeParent"),
            "csv": ("spectrumCSVDownloaded", "csvReloadRecovered", "noDuplicateCSVJobs"),
        }
        if not all(browser[field] is True for field in facts[label]):
            raise ValueError("Required spectrum browser behavior is missing")
    report.update(
        component_sha256=base.sha(base.local(root, profile["component_manifest"])),
        restore_sha256=base.sha(base.local(root, profile["restore_receipt"])),
        selected_restore="Exact spectrum peaks/CSV and rotated pending authority",
        historical_declarations_changed=False,
    )
    return report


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
