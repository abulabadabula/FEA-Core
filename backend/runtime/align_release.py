"""Align packaging bytes with the approved numerical image; never run application tests."""

import hashlib
import json
import os
import zipfile
from pathlib import Path, PurePosixPath


def normalized_hash(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def approved_sources(project: Path) -> list[tuple[Path, bytes]]:
    runtime = project / "runtime"
    release = json.loads((runtime / "release.json").read_text(encoding="utf-8"))
    if (
        release.get("schema") not in {"fea-runtime-artifact/1", "fea-runtime-artifact/2"}
        or release.get("wheel") != "fea_backend-0.1.0-py3-none-any.whl"
    ):
        raise RuntimeError("Invalid pinned runtime artifact descriptor")
    if release["schema"] == "fea-runtime-artifact/2" and (
        release.get("delivery") != "reviewed-wheel-on-approved-dependencies/1"
        or release.get("dependency_snapshot_wheel_sha256")
        != "77b5e88f1ede1bdaf873f24dfe9d31dce05919c4a9e0cd0b2cd0e1bd928fd596"
    ):
        raise RuntimeError("Unreviewed runtime dependency image")
    if os.environ.get("FEA_CLOUD_ANALYSIS_ENABLED", "").lower() == "true" and (
        os.environ.get("FEA_CLOUD_SNAPSHOT_ID") != release["snapshot_id"]
    ):
        raise RuntimeError("Runtime artifact and approved snapshot differ")
    wheel = (runtime / release["wheel"]).read_bytes()
    if hashlib.sha256(wheel).hexdigest() != release["sha256"]:
        raise RuntimeError("Pinned runtime wheel checksum differs")
    source = (project / "src/fea_backend").resolve(strict=True)
    from io import BytesIO

    with zipfile.ZipFile(BytesIO(wheel)) as archive:
        prefix = "fea_backend/"
        receipt = json.loads(archive.read(prefix + "solvers/native/cloud_receipt.json"))
        expected = receipt["source_hashes"]
        existing = {
            p.relative_to(source).as_posix()
            for p in source.rglob("*.py")
            if "_migrations" not in p.relative_to(source).parts
        }
        if receipt.get("generated_locally") is not True or set(expected) != existing:
            raise RuntimeError("Pinned runtime source coverage differs")
        validated = []
        for name, fingerprint in expected.items():
            relative = PurePosixPath(name)
            target = source / name
            if (
                relative.is_absolute()
                or ".." in relative.parts
                or not name.endswith(".py")
                or target.is_symlink()
                or not target.resolve().is_relative_to(source)
            ):
                raise RuntimeError("Unsafe pinned source path")
            data = archive.read(prefix + name)
            if (
                normalized_hash(data) != fingerprint
                or normalized_hash(target.read_bytes()) != fingerprint
            ):
                raise RuntimeError("Pinned artifact does not match reviewed source: " + name)
            validated.append((target, data))
        receipt_path = source / "solvers/native/cloud_receipt.json"
        if json.loads(receipt_path.read_text(encoding="utf-8")) != receipt:
            raise RuntimeError("Pinned local qualification differs")
        return validated


def align_release(project: Path) -> int:
    # Validate everything before writing. Only CRLF/LF differences are permitted.
    sources = approved_sources(project)
    for target, data in sources:
        target.write_bytes(data)
    return len(sources)


if __name__ == "__main__":
    print(
        "Aligned approved runtime package sources:",
        align_release(Path(__file__).resolve().parents[1]),
    )
