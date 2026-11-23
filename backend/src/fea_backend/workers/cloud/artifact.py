"""Fixed deployment artifact, uploaded without installing packages or building a VM image."""

import hashlib
import json
from functools import lru_cache
from pathlib import Path

from fea_backend.errors import BackendError


def release_directory() -> Path:
    # Source checkout and installed Vercel package layouts both lead to the bundle root.
    # Search ancestors of trusted code first; an attempt's working directory cannot shadow it.
    for parent in Path(__file__).resolve().parents:
        if (parent / "runtime/release.json").is_file():
            return parent / "runtime"
    candidate = Path.cwd() / "runtime"
    if candidate.joinpath("release.json").is_file():
        return candidate
    raise BackendError("PINNED_RUNTIME_UNAVAILABLE", "Fixed runtime artifact is missing")


@lru_cache(maxsize=1)
def runtime_wheel(snapshot: str) -> tuple[bytes, str]:
    try:
        root = release_directory()
        release = json.loads((root / "release.json").read_bytes())
        if (
            release["schema"] != "fea-runtime-artifact/2"
            or release["delivery"] != "reviewed-wheel-on-approved-dependencies/1"
            or release["snapshot_id"] != snapshot
            or release["wheel"] != "fea_backend-0.1.0-py3-none-any.whl"
            or release["dependency_snapshot_wheel_sha256"]
            != "77b5e88f1ede1bdaf873f24dfe9d31dce05919c4a9e0cd0b2cd0e1bd928fd596"
        ):
            raise ValueError("Runtime dependency image differs")
        with (root / release["wheel"]).open("rb") as stream:
            data = stream.read(2_097_153)
        if len(data) > 2_097_152 or hashlib.sha256(data).hexdigest() != release["sha256"]:
            raise ValueError("Runtime artifact differs")
        return data, release["sha256"]
    except (OSError, ValueError, KeyError, TypeError):
        raise BackendError(
            "PINNED_RUNTIME_UNAVAILABLE", "Fixed runtime artifact is invalid"
        ) from None
