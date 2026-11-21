"""Keep installed wheel metadata; omit only NumPy/SciPy distribution test suites."""

import os
import shutil
import sys
import sysconfig
from pathlib import Path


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
    print("Omitted distribution test directories:", trim_distribution_tests(site))
