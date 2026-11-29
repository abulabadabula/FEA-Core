"""Local receipt validation must never invoke numerical fixtures at hosted registration."""

import json

import pytest

from fea_backend.errors import BackendError
from fea_backend.solvers.native import cloud_receipt
from fea_backend.solvers.registry import production_registry


def test_offline_registry_never_calls_benchmarks(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Hosted benchmark invoked")

    monkeypatch.setattr("fea_backend.solvers.native.verification.verification_report", forbidden)
    monkeypatch.setattr("fea_backend.solvers.native.verification.verify", forbidden)
    monkeypatch.setattr("fea_backend.solvers.native.kernel.solve", forbidden)
    for module in ("frame3d", "shell", "connected3d", "modal"):
        monkeypatch.setattr(f"fea_backend.solvers.native.{module}.verification.verify", forbidden)
    cloud_receipt.manifest.cache_clear()
    engines = ("native-2d", "native-3d", "native-shell-3d", "native-connected-3d", "native-modal-3d")
    assert len(production_registry(engines, offline_receipt=True).available()) == 5
    cloud_receipt.manifest.cache_clear()


@pytest.mark.parametrize("tamper", ["source", "dependency", "evidence", "missing", "spatial", "modal", "pdelta"])
def test_tampered_or_missing_receipt_fails_closed(monkeypatch, tmp_path, tamper):
    data = json.loads(cloud_receipt.MANIFEST.read_text())
    path = tmp_path / "receipt.json"
    if tamper == "source":
        data["source_hashes"]["config.py"] = "0" * 64
    elif tamper == "dependency":
        data["dependencies"]["numpy"] = "0.0"
    elif tamper == "evidence":
        data["report"]["tampered"] = True
    elif tamper == "spatial":
        data["spatial"]["native-connected-3d"]["evidence_json"] = '{}'
    if tamper == "modal":
        data["modal"]["evidence_json"] = "[]"
    if tamper == "pdelta":
        data["pdelta"]["evidence_json"] = "{}"
    if tamper != "missing":
        path.write_text(json.dumps(data))
    monkeypatch.setattr(cloud_receipt, "MANIFEST", path)
    cloud_receipt.manifest.cache_clear()
    try:
        with pytest.raises(BackendError) as caught:
            cloud_receipt.manifest()
        assert caught.value.code == "CAPABILITY_VERIFICATION_FAILED"
    finally:
        cloud_receipt.manifest.cache_clear()


def test_local_numerical_pipeline_accepts_fixed_receipt(monkeypatch, tmp_path):
    import sys

    from fea_backend.workers.child import main
    from fea_backend.workers.runner.numerical import validate_output
    from tests.reliability.workers.test_numerical import context

    monkeypatch.setenv("FEA_OFFLINE_VERIFICATION", "1")
    frozen = context(production_registry(("native-2d",), offline_receipt=True))
    directory = tmp_path / "attempt"
    directory.mkdir()
    context_file = tmp_path / "context.json"
    context_file.write_text(frozen.model_dump_json(), encoding="utf-8")
    monkeypatch.chdir(directory)
    monkeypatch.setattr(sys, "argv", ["local-child", str(context_file)])
    assert main() == 0
    assert validate_output(frozen, directory).quality == "passed"
