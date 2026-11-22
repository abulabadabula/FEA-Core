"""Keep installed wheel metadata; omit only NumPy/SciPy distribution test suites."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import sysconfig
import zipfile
from pathlib import Path


def install_pinned_wheel(project: Path) -> None:
    release = json.loads((project / "runtime/release.json").read_text(encoding="utf-8"))
    if release.get("wheel") != "fea_backend-0.1.0-py3-none-any.whl":
        raise RuntimeError("Unexpected approved runtime wheel")
    wheel = project / "runtime" / release["wheel"]
    if hashlib.sha256(wheel.read_bytes()).hexdigest() != release["sha256"]:
        raise RuntimeError("Pinned runtime wheel checksum differs")
    # Local artifact only; no dependency resolution, imports, or numerical self-tests.
    subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            sys.executable,
            "--no-deps",
            "--reinstall",
            str(wheel),
        ],
        check=True,
    )
    installed = Path(sysconfig.get_paths()["purelib"]) / "fea_backend"
    with zipfile.ZipFile(wheel) as archive:
        receipt = json.loads(archive.read("fea_backend/solvers/native/cloud_receipt.json"))
        for relative in receipt["source_hashes"]:
            if (installed / relative).read_bytes() != archive.read("fea_backend/" + relative):
                raise RuntimeError("Installed runtime bytes differ from approved numerical image")


def trim_distribution_tests(site: Path) -> int:
    site = site.resolve(strict=True)
    count = 0
    for package in ("numpy", "scipy"):
        root = site / package
        if not root.is_dir() or root.is_symlink():
            raise RuntimeError("Expected installed numerical package")
        # No executable, numerical source, data directory or package metadata is removed.
        targets = [p for p in root.rglob("tests") if p.is_dir()]
        for target in targets:
            if (
                target.is_symlink()
                or target.is_junction()
                or not target.resolve().is_relative_to(root.resolve())
            ):
                raise RuntimeError("Distribution test path escapes package")
        # Ancestors first; nested tests disappear with their parent.
        for target in sorted(targets, key=lambda p: len(p.parts)):
            if target.exists():
                shutil.rmtree(target)
                count += 1
    return count


if __name__ == "__main__":
    environment = os.environ.get("UV_PROJECT_ENVIRONMENT")
    if sys.platform != "linux" or not environment:
        raise RuntimeError("This installer only runs in the Vercel Linux build environment")
    site = Path(sysconfig.get_paths()["purelib"]).resolve(strict=True)
    if not site.is_relative_to(Path(environment).resolve(strict=True)):
        raise RuntimeError("Installer Python does not belong to the build virtualenv")
    install_pinned_wheel(Path(__file__).resolve().parent)
    print("Installed approved numerical image package")
    print("Omitted distribution test directories:", trim_distribution_tests(site))
