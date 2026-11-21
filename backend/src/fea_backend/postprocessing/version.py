"""Lightweight trusted implementation pin; usable in planning without importing numerics."""

from pathlib import Path

from fea_backend.domain.serialization import digest

VERSION = "fea-post/1"


def implementation_hash() -> str:
    root = Path(__file__).resolve().parent
    paths = [
        root / name
        for name in (
            "processor.py",
            "inputs.py",
            "member_rows.py",
            "quality.py",
            "recovery.py",
            "combinations.py",
            "plane_bundle.py",
            "plane.py",
            "plane_members.py",
            "plane_combinations.py",
            "equal.py",
            "equal_bundle.py",
            "affine_members.py",
            "affine_bundle.py",
            "diaphragm_bundle.py",
            "body_bundle.py",
            "body.py",
            "diaphragm.py",
            "version.py",
            "shell.py",
            "shell_bundle.py",
            "mesh_rows.py",
            "spatial_connections.py",
            "shear_reference.py",
            "surface_reference.py",
            "planar_surface_reference.py",
        )
    ]
    paths += [
        root.parent / "domain" / name
        for name in (
            "results.py",
            "contracts.py",
            "plane.py",
            "mesh_binding.py",
            "equal_results.py",
            "equal.py",
            "diaphragm_results.py",
            "body_results.py",
            "body.py",
            "diaphragm.py",
            "shell_results.py",
            "spatial_connections.py",
            "models.py",
        )
    ]
    return digest(
        b"".join(path.name.encode() + b"\0" + path.read_bytes() + b"\0" for path in paths)
    )
