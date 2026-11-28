"""Local packaging regression: Git LF sources and the approved VM wheel must agree."""

import importlib.util
import json
import shutil
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest

from fea_backend.postprocessing.version import implementation_hash

BACKEND = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "fea_release_alignment", BACKEND / "runtime/align_release.py"
)
alignment = importlib.util.module_from_spec(spec)
spec.loader.exec_module(alignment)


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    monkeypatch.delenv("FEA_CLOUD_ANALYSIS_ENABLED", raising=False)
    shutil.copytree(
        BACKEND / "runtime", tmp_path / "runtime", ignore=shutil.ignore_patterns("__pycache__")
    )
    source = BACKEND / "src/fea_backend"
    for path in source.rglob("*.py"):
        if "_migrations" in path.relative_to(source).parts:
            continue
        target = tmp_path / "src/fea_backend" / path.relative_to(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    receipt = "src/fea_backend/solvers/native/cloud_receipt.json"
    shutil.copyfile(BACKEND / receipt, tmp_path / receipt)
    return tmp_path


def post_hash(package):
    original = Path.read_bytes
    installed = BACKEND / "src/fea_backend"

    def read(path):
        return original(package / path.relative_to(installed))

    with patch.object(Path, "read_bytes", read):
        return implementation_hash()


def test_real_postprocessor_matches_snapshot_after_git_checkout_alignment(checkout):
    package = checkout / "src/fea_backend"
    release = json.loads((checkout / "runtime/release.json").read_text())
    frozen = release["postprocessor_hash"]
    assert post_hash(package) != frozen  # Reproduces the actual failed cloud plan.
    receipt = json.loads((package / "solvers/native/cloud_receipt.json").read_text())
    expected_files = len(receipt["source_hashes"])
    assert alignment.align_release(checkout) == expected_files
    assert post_hash(package) == frozen
    assert alignment.align_release(checkout) == expected_files  # Repeat build is safe.
    with zipfile.ZipFile(checkout / "runtime" / release["wheel"]) as archive:
        for target, data in alignment.approved_sources(checkout):
            assert (
                target.read_bytes()
                == data
                == archive.read("fea_backend/" + target.relative_to(package).as_posix())
            )


@pytest.mark.parametrize("tamper", ["source", "extra_source", "wheel", "receipt", "snapshot"])
def test_stale_or_tampered_artifact_refuses_before_any_source_write(checkout, monkeypatch, tamper):
    package = checkout / "src/fea_backend"
    witness = package / "postprocessing/processor.py"
    before = witness.read_bytes()
    if tamper == "source":
        target = package / "config.py"
        target.write_bytes(target.read_bytes() + b"# unexpected change\n")
    elif tamper == "extra_source":
        (package / "unreviewed.py").write_text("pass")
    elif tamper == "wheel":
        path = checkout / "runtime/fea_backend-0.1.0-py3-none-any.whl"
        path.write_bytes(path.read_bytes() + b"tampered")
    elif tamper == "receipt":
        path = package / "solvers/native/cloud_receipt.json"
        data = json.loads(path.read_text())
        data["generated_locally"] = False
        path.write_text(json.dumps(data))
    else:
        monkeypatch.setenv("FEA_CLOUD_ANALYSIS_ENABLED", "true")
        monkeypatch.setenv("FEA_CLOUD_SNAPSHOT_ID", "snap_wrong")
    with pytest.raises(RuntimeError):
        alignment.align_release(checkout)
    assert witness.read_bytes() == before


def test_build_installs_exact_approved_wheel_without_dependency_resolution(checkout, monkeypatch):
    build_spec = importlib.util.spec_from_file_location(
        "fea_build_installer", BACKEND / "vercel_build.py"
    )
    installer = importlib.util.module_from_spec(build_spec)
    build_spec.loader.exec_module(installer)
    calls = []
    site = checkout / "local-installation"
    with zipfile.ZipFile(checkout / "runtime/fea_backend-0.1.0-py3-none-any.whl") as archive:
        archive.extractall(site)  # Trusted local artifact in disposable pytest directory only.
    monkeypatch.setattr(installer.sysconfig, "get_paths", lambda: {"purelib": str(site)})
    monkeypatch.setattr(installer.subprocess, "run", lambda args, **kw: calls.append((args, kw)))
    installer.install_pinned_wheel(checkout)
    args, options = calls.pop()
    assert args[:3] == ["uv", "pip", "install"]
    assert "--no-deps" in args and "--reinstall" in args and options == {"check": True}
    assert args[-1] == str(checkout / "runtime/fea_backend-0.1.0-py3-none-any.whl")
    path = checkout / "runtime/fea_backend-0.1.0-py3-none-any.whl"
    path.write_bytes(path.read_bytes() + b"tampered")
    with pytest.raises(RuntimeError):
        installer.install_pinned_wheel(checkout)
    assert not calls
