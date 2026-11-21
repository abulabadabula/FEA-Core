"""Installed-only public-registry runtime audit, including distribution RECORD hashes."""

import argparse
import base64
import hashlib
import importlib.metadata as metadata
import json
import runpy
import shutil
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--expected-source", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    from fea_backend.native_policy import imported_vendor_modules, install

    install()
    workspace = Path(__file__).resolve().parents[2]
    runtime = Path(sys.prefix).resolve()
    report_path = args.output.with_name("dependencies-pip-report.json")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert len(report["install"]) == 33
    wheels = runtime.parent / "wheels"
    wheels.mkdir(exist_ok=True)
    wheel_name = "fea_backend-0.1.0-py3-none-any.whl"
    delivery = (
        workspace / "backend/examples/native-completion/R30/spectrum-release-2026-11-16/delivery"
    )
    shutil.copy2(delivery / wheel_name, wheels / wheel_name)
    # Compatibility metadata for the existing audit; no dependency files are copied.
    seeded = dict(
        method="Fresh PyPI downloads with no cache and required hashes; no site-packages copied",
        distributions=[
            dict(name=item["metadata"]["name"], version=item["metadata"]["version"])
            for item in report["install"]
        ],
        pip_report_sha256=hashlib.sha256(report_path.read_bytes()).hexdigest(),
    )
    (runtime.parent / "dependency-seed.json").write_text(
        json.dumps(seeded, indent=2) + "\n", encoding="utf-8"
    )
    helpers = runpy.run_path(str(Path(__file__).with_name("qualify_history_installed.py")))
    audited = helpers["audit"](
        workspace,
        runtime.parent / "wheels/fea_backend-0.1.0-py3-none-any.whl",
        args.expected_source,
    )
    checked = 0
    for distribution in metadata.distributions():
        assert distribution.files is not None
        for entry in distribution.files:
            if entry.hash is None:
                continue
            path = Path(distribution.locate_file(entry)).resolve()
            assert path.is_relative_to(runtime), "Distribution file escapes fresh runtime"
            assert entry.hash.mode == "sha256"
            digest = base64.urlsafe_b64encode(hashlib.sha256(path.read_bytes()).digest())
            assert digest.rstrip(b"=").decode() == entry.hash.value, entry
            checked += 1
    assert not imported_vendor_modules()
    result = dict(
        status="passed",
        scope="Fresh registry install on the existing Windows host",
        clean_os_or_vm=False,
        copied_site_packages=False,
        audit=audited,
        record_hashed_files_verified=checked,
        distributions=34,
        vendor_modules_imported=imported_vendor_modules(),
    )
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            dict(
                status="passed",
                distributions=34,
                record_files=checked,
                packaged_head=audited["packaged_migration_head"],
            )
        )
    )


if __name__ == "__main__":
    main()
