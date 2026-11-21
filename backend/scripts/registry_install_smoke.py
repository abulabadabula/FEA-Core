"""Fresh hash-pinned public-registry install on the current Windows host, never a VM claim."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

BACKEND = Path(__file__).resolve().parents[1]
DELIVERY = BACKEND / "examples/native-completion/R30/spectrum-release-2026-11-16/delivery"
OUTPUT = BACKEND / "examples/native-completion/R30/registry-smoke-2026-11-16-a"
RUNTIME = BACKEND / ".tools/registry-smoke-2026-11-16-a/runtime"


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    assert RUNTIME.resolve().is_relative_to((BACKEND / ".tools").resolve())
    assert not RUNTIME.exists(), "A fresh attempt needs a new suffix; never overwrite a runtime"
    manifest = json.loads((DELIVERY / "delivery.json").read_text(encoding="utf-8"))
    for name, metadata in manifest["files"].items():
        assert hashlib.sha256((DELIVERY / name).read_bytes()).hexdigest() == metadata["sha256"]
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("PIP_", "UV_", "FEA_"))
        and key not in {"PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"}
    }
    env["PIP_CONFIG_FILE"] = os.devnull
    python = RUNTIME / "Scripts/python.exe"
    commands = [
        [sys._base_executable, "-m", "venv", "--without-pip", str(RUNTIME)],
        [
            sys._base_executable,
            "-m",
            "pip",
            "--python",
            str(python),
            "--disable-pip-version-check",
            "install",
            "--no-cache-dir",
            "--index-url",
            "https://pypi.org/simple",
            "--only-binary=:all:",
            "--require-hashes",
            "--retries",
            "1",
            "--timeout",
            "15",
            "--report",
            str(OUTPUT / "dependencies-pip-report.json"),
            "-r",
            str(DELIVERY / "base-sdk-requirements.txt"),
        ],
        [
            sys._base_executable,
            "-m",
            "pip",
            "--python",
            str(python),
            "--disable-pip-version-check",
            "install",
            "--no-cache-dir",
            "--no-index",
            "--no-deps",
            "--report",
            str(OUTPUT / "application-pip-report.json"),
            str(DELIVERY / "fea_backend-0.1.0-py3-none-any.whl"),
        ],
    ]
    receipts = []
    write(
        OUTPUT / "scope.json",
        dict(
            scope="Fresh public-registry runtime on the existing Windows host",
            clean_os_or_vm=False,
            copied_site_packages=False,
            cache_enabled=False,
            hashes_required=True,
            source_builds_allowed=False,
            runtime=str(RUNTIME),
            main_runtime_or_database_changed=False,
        ),
    )
    for index, command in enumerate(commands):
        print("Installation step " + str(index + 1), flush=True)
        with (OUTPUT / ("step-" + str(index + 1) + ".log")).open("w", encoding="utf-8") as log:
            result = subprocess.run(
                command, cwd=OUTPUT, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=600
            )
        receipts.append(dict(argv=command, exit_code=result.returncode))
        write(OUTPUT / "commands.json", receipts)
        if result.returncode:
            write(
                OUTPUT / "installation.json",
                dict(
                    status="INSTALLATION_FAILED",
                    failed_step=index + 1,
                    clean_os_or_vm=False,
                    commands=receipts,
                    source_or_pins_changed=False,
                    services_not_started=True,
                ),
            )
            return result.returncode
    report = json.loads((OUTPUT / "dependencies-pip-report.json").read_text(encoding="utf-8"))
    for item in report["install"]:
        assert urlparse(item["download_info"]["url"]).hostname == "files.pythonhosted.org"
        assert "sha256" in item["download_info"]["archive_info"]["hashes"]
    write(
        OUTPUT / "installation.json",
        dict(
            status="INSTALLED_PENDING_RUNTIME_SMOKE",
            clean_os_or_vm=False,
            registry_distributions=len(report["install"]),
            copied_site_packages=False,
            commands=receipts,
            source_or_pins_changed=False,
        ),
    )
    print("Fresh registry installation completed; runtime smoke is still required.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
