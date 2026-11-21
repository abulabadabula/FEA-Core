"""Operator-only parser checks; synthetic receipts establish no FEA capability."""

from copy import deepcopy

import pytest

from scripts import check_milestone as base
from scripts.check_spectrum_milestone import (
    MILESTONE,
    SPECTRUM,
    selected_scope,
    verify_profile,
    verify_restore,
)


def profile():
    return dict(
        version="fea-milestone-profile/2",
        milestone=MILESTONE,
        platform="win32",
        deployment="local",
        analyses=SPECTRUM["analyses"],
        engines=SPECTRUM["engines"],
        required_nodes={
            gate: ["tests/" + module + ".py::test_example" for module in modules]
            for gate, modules in SPECTRUM["modules"].items()
        },
        browser_receipts={label: label + ".json" for label in SPECTRUM["browser_labels"]},
        disabled_features=sorted(SPECTRUM["disabled"]),
        excluded=["Unselected physics/platforms"],
        scope={
            analysis: dict.fromkeys(
                ("geometry", "material", "loads", "outputs", "scale"), "Bounded synthetic fixture"
            )
            for analysis in SPECTRUM["analyses"]
        },
        limits={"scale": "Small synthetic only"},
    )


def test_new_scope_does_not_expand_or_mutate_old_declarations():
    original = base.ADVANCED
    snapshot = deepcopy(original)
    verify_profile(profile())
    assert base.ADVANCED is original and original == snapshot and MILESTONE not in original
    with pytest.raises(ValueError, match="Undeclared advanced milestone"):
        base.verify_profile(profile())
    with pytest.raises(RuntimeError), selected_scope():
        raise RuntimeError("Ensure registry restoration after errors")
    assert base.ADVANCED is original and original == snapshot


@pytest.mark.parametrize("change", ["restore", "browser", "physics", "platform"])
def test_incomplete_or_expanded_scope_is_refused(change):
    value = profile()
    if change == "restore":
        value["required_nodes"]["G1-R"] = []
    elif change == "browser":
        value["browser_receipts"].pop("wait")
    elif change == "physics":
        value["disabled_features"].remove("missing_mass")
    else:
        value["platform"] = "linux"
    with pytest.raises(ValueError):
        verify_profile(value)


def restored():
    return dict(
        status="passed",
        vendor_modules_imported=[],
        schema_revision="0027_material_static_diagnostics",
        audit=dict(source_count=386, audited_files=416, distributions=["synthetic"] * 34),
        **dict.fromkeys(
            (
                "old_credentials_rejected",
                "peaks_exact",
                "csv_metadata_exact",
                "queued_dependency_cancelled_without_attempt",
                "reservation_refunded",
                "archive_unchanged",
            ),
            True,
        ),
    )


@pytest.mark.parametrize("change", ["peaks", "authority", "head", "vendor"])
def test_stale_or_incomplete_restored_data_is_refused(change):
    value = restored()
    verify_restore(value)
    if change == "peaks":
        value["peaks_exact"] = False
    elif change == "authority":
        value["queued_dependency_cancelled_without_attempt"] = False
    elif change == "head":
        value["schema_revision"] = "0016_spectrum_waiting"
    else:
        value["vendor_modules_imported"] = ["pynite"]
    with pytest.raises(ValueError):
        verify_restore(value)
