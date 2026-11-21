"""A repeated completion step must preserve its earlier accepted receipts."""

import pytest

from tests import evidence


def test_new_run_preserves_prior_step_replay(tmp_path, monkeypatch):
    monkeypatch.setattr(evidence, "__file__", str(tmp_path / "backend/tests/evidence.py"))
    monkeypatch.setenv("FEA_NATIVE_EVIDENCE_STEP", "R11")
    monkeypatch.delenv("FEA_NATIVE_EVIDENCE_RUN", raising=False)
    prior = evidence.completion_evidence("R07") / "receipt.json"
    prior.write_bytes(b"original")
    monkeypatch.setenv("FEA_NATIVE_EVIDENCE_RUN", "S2")
    current = evidence.completion_evidence("R07") / "receipt.json"
    current.write_bytes(b"current")
    assert current != prior and current.parts[-3:] == ("S2", "r07-replay", "receipt.json")
    assert prior.read_bytes() == b"original"


@pytest.mark.parametrize("run", ["../S1", "/tmp", "C:\\tmp", "S2/sub", ".", "S2%2fS1"])
def test_evidence_namespace_cannot_escape_stage(tmp_path, monkeypatch, run):
    monkeypatch.setattr(evidence, "__file__", str(tmp_path / "backend/tests/evidence.py"))
    monkeypatch.setenv("FEA_NATIVE_EVIDENCE_STEP", "R11")
    monkeypatch.setenv("FEA_NATIVE_EVIDENCE_RUN", run)
    with pytest.raises(ValueError):
        evidence.completion_evidence("R07")
    assert not (tmp_path / "backend/examples").exists()
