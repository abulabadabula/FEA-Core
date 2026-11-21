"""Read-only review of delivered bytes and existing evidence; no acceptance grant."""

import hashlib
import json
import zipfile
from pathlib import Path

from scripts import check_milestone as base
from scripts import check_spectrum_milestone as spectrum

ROOT = base.ROOT
R30 = ROOT / "backend/examples/native-completion/R30"
OUTPUT = R30 / "user-acceptance-review-2026-11-16"


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def verify_archive(path):
    with zipfile.ZipFile(path) as archive:
        assert archive.testzip() is None, "Archive CRC validation failed"
        entries = []
        for name in archive.namelist():
            relative = Path(name.replace("\\", "/"))
            assert not relative.is_absolute() and not relative.drive
            assert ".." not in relative.parts
            assert relative.name.lower() not in {".env", ".pgpass", "credential.json"}
            assert not any(
                part.lower() in {"tests", ".git", ".venv", ".pg-test"} for part in relative.parts
            )
            entries.append(name)
    return dict(
        entries=len(entries),
        crc_passed=True,
        paths_safe=True,
        private_configuration_or_test_directories=False,
    )


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    delivery = R30 / "spectrum-release-2026-11-16/delivery"
    manifest = base.read(delivery / "delivery.json")
    assert manifest["full_g1_release_allowed"] is False
    assert set(manifest["files"]) == {
        "fea_backend-0.1.0-py3-none-any.whl",
        "frontend-local.zip",
        "base-sdk-requirements.txt",
    }
    files, checksums = {}, {}
    for name, expected in manifest["files"].items():
        path = delivery / name
        assert base.sha(path) == expected["sha256"]
        assert path.stat().st_size == expected["bytes"]
        files[name] = dict(**expected, verified=True)
        if path.suffix in {".whl", ".zip"}:
            files[name]["archive"] = verify_archive(path)
        checksums[path.relative_to(ROOT).as_posix()] = base.sha(path)
    gates = {}
    for label, directory, checker in (
        ("S2", "S2-Windows-local-2026-11-16", base),
        ("S3", "S3-Windows-local-2026-11-16", base),
        ("spectrum", "S2-spectrum-Windows-local-2026-11-16", spectrum),
    ):
        evidence = R30 / directory
        report = checker.build_report(evidence)
        assert report["status"] == "READY_FOR_REVIEW"
        assert report["full_g1_release_allowed"] is False
        write(OUTPUT / (label + "-review-gate.json"), report)
        gates[label] = dict(
            status=report["status"],
            full_g1_release_allowed=False,
            profile_sha256=base.sha(evidence / "profile.json"),
        )
    smoke_dir = R30 / "registry-smoke-2026-11-16-a"
    smoke = base.read(smoke_dir / "smoke.json")
    assert smoke["status"] == "PASSED_FRESH_REGISTRY_CURRENT_WINDOWS_HOST"
    assert smoke["pip_dependency_check_passed"] and not smoke["clean_os_or_vm"]
    for name, expected in smoke["checksums"].items():
        assert base.sha(base.local(ROOT, name)) == expected, name
    clean_os = base.read(smoke_dir / "clean-os-status.json")
    assert clean_os["status"] == "BLOCKED_NOT_RUN" and clean_os["user_confirmed"]
    for path in (
        delivery / "delivery.json",
        smoke_dir / "smoke.json",
        smoke_dir / "clean-os-status.json",
        delivery / "README.md",
        ROOT / "backend/docs/release/user-acceptance-handoff.md",
        Path(__file__).resolve(),
    ):
        checksums[path.relative_to(ROOT).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    result = dict(
        status="PACKAGE_REVIEW_PASSED_AWAITING_USER_MODEL",
        gates=gates,
        files=files,
        fresh_registry_current_host="passed",
        clean_os=clean_os,
        own_model_execution="NOT_RUN_PENDING_MODEL",
        user_confirmed_no_model=True,
        user_acceptance_granted=False,
        full_g1_release_allowed=False,
        new_numerical_or_browser_tests_run=False,
        product_defect_found_by_artifact_checks=False,
        review_findings=[
            dict(
                id="R1",
                kind="handoff",
                status="resolved_by_dated_handoff",
                finding="Prior delivery README predates fresh-host "
                "registry smoke and clean-OS closeout; use the dated acceptance handoff.",
            ),
            dict(
                id="R2",
                kind="known_limitation",
                finding="Dense float64 tables can be cramped "
                "in narrow panels; user readability review remains pending.",
            ),
            dict(
                id="R3",
                kind="scope",
                finding="Synthetic fixtures do not establish engineering "
                "capacity, timestep adequacy or suitability for a real project.",
            ),
            dict(
                id="R4",
                kind="pending_input",
                finding="User has no own-work model available; "
                "no model or acceptance outcome is fabricated.",
            ),
        ],
        checksums=checksums,
    )
    write(OUTPUT / "review.json", result)
    print(
        json.dumps(
            dict(
                status=result["status"],
                selected_gates=3,
                delivered_files=3,
                user_acceptance_granted=False,
            )
        )
    )


if __name__ == "__main__":
    main()
