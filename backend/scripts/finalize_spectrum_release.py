"""Execute release gates and checksum the consolidated review files."""

import json
import os
import shutil
import subprocess
import sys

from scripts import check_milestone as base

ROOT = base.ROOT
BACKEND = ROOT / "backend"
R30 = BACKEND / "examples/native-completion/R30"
HERE = R30 / "spectrum-release-2026-11-16"


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def main():
    HERE.mkdir(parents=True, exist_ok=True)
    commands, preserved, profiles = [], {}, {}
    for label, directory, module in (
        ("S2", "S2-Windows-local-2026-11-16", "scripts.check_milestone"),
        ("S3", "S3-Windows-local-2026-11-16", "scripts.check_milestone"),
        ("S2-spectrum", "S2-spectrum-Windows-local-2026-11-16", "scripts.check_spectrum_milestone"),
    ):
        evidence = R30 / directory
        original = {
            name: base.sha(evidence / name)
            for name in ("profile.json", "frozen-inputs.json", "milestone.json")
        }
        for full in (False, True):
            output = HERE / (label + ("-full-g1.json" if full else "-milestone.json"))
            argv = [
                sys.executable,
                "-m",
                module,
                "--evidence",
                str(evidence),
                "--output",
                str(output),
            ] + (["--require-g1"] if full else [])
            result = subprocess.run(
                argv,
                cwd=BACKEND,
                env={**os.environ, "PYTHONPATH": "src"},
                capture_output=True,
                text=True,
                timeout=120,
            )
            commands.append(
                dict(
                    argv=argv,
                    exit_code=result.returncode,
                    stdout=result.stdout,
                    stderr=result.stderr,
                    require_full_g1=full,
                )
            )
            write(HERE / "gate-commands.json", commands)
            assert result.returncode == (2 if full else 0), label + ": unexpected gate result"
            report = base.read(output)
            assert report["status"] == "READY_FOR_REVIEW"
            assert report["full_g1_release_allowed"] is False
        assert original == {name: base.sha(evidence / name) for name in original}
        preserved[label] = original
        profiles[label] = evidence
    ordinary = set()
    postgres, browser, pg_profiles = set(), set(), 0
    for evidence in profiles.values():
        for spec in base.read(evidence / "runs.json").values():
            native = base.read(base.local(ROOT, spec["native"]))
            if spec["kind"] == "ordinary":
                ordinary.update(native["selected"])
            else:
                pg_profiles += 1
                postgres.update(native["selected"])
                if native["optional_suites_enabled"]["browser"]:
                    browser.update(native["selected"])
    assert (len(ordinary), len(postgres), len(browser), pg_profiles) == (2814, 102, 15, 30)
    prior = R30 / "final-refresh-2026-11-16/delivery"
    prior_manifest = base.read(prior / "delivery.json")
    delivery = HERE / "delivery"
    delivery.mkdir(exist_ok=True)
    files = {}
    for name, metadata in prior_manifest["files"].items():
        assert name in {
            "fea_backend-0.1.0-py3-none-any.whl",
            "frontend-local.zip",
            "base-sdk-requirements.txt",
        }
        source, target = prior / name, delivery / name
        assert base.sha(source) == metadata["sha256"] and source.stat().st_size == metadata["bytes"]
        if target.exists():
            assert base.sha(target) == metadata["sha256"]
        else:
            shutil.copy2(source, target)
        files[name] = dict(sha256=base.sha(target), bytes=target.stat().st_size)
    checker = BACKEND / "scripts/check_milestone.py"
    old = base.read(profiles["S2"] / "frozen-inputs.json")
    assert base.sha(checker) == old["tools"]["backend/scripts/check_milestone.py"]
    result = dict(
        status="READY_FOR_REVIEW_SELECTED_WINDOWS_LOCAL",
        platform="win32",
        deployment="local",
        ready_scopes={
            label: base.read(path / "profile.json")["milestone"] for label, path in profiles.items()
        },
        ordinary_passed_reused=2814,
        frontend_passed_reused=225,
        postgres_passed_distinct=102,
        postgres_passing_profiles=30,
        browser_workflows_included=15,
        spectrum_postgres_cases=17,
        fresh_runtime_cases_this_update=1,
        operator_parser_checks=9,
        original_declarations_and_receipts=preserved,
        full_g1_release_allowed=False,
        application_changed=False,
        schema_head="0027_material_static_diagnostics",
        package_version="0.1.0",
        files=files,
        previous_delivery=str(prior.relative_to(ROOT)),
        gate_receipts={path.name: base.sha(path) for path in HERE.glob("*.json")},
        deferred=[
            "Clean registry/VM installation",
            "Linux/cloud",
            "Expanded capacity",
            "Unselected physics/reports",
            "Deployment, real-data cutover and user acceptance",
        ],
        no_private_configuration_or_database_packaged=True,
    )
    write(delivery / "delivery.json", result)
    print(
        json.dumps(
            dict(
                status=result["status"],
                distinct_postgres=102,
                browser_workflows=15,
                full_g1_release_allowed=False,
            )
        )
    )


if __name__ == "__main__":
    main()
