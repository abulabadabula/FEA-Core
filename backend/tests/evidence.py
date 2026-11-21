"""Keep historical completion receipts immutable when later steps replay their checks."""

import os
import re
from pathlib import Path


def completion_evidence(step: str) -> Path:
    active = os.environ.get("FEA_NATIVE_EVIDENCE_STEP", step)
    if re.fullmatch(r"R[0-9]{2}", active) is None:
        raise ValueError("Invalid native evidence step")
    root = Path(__file__).resolve().parents[1] / "examples/native-completion" / active
    run = os.environ.get("FEA_NATIVE_EVIDENCE_RUN", "")
    if run:
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", run) is None:
            raise ValueError("Invalid native evidence run")
        root /= run
    if active != step:
        root /= step.lower() + "-replay"
    root.mkdir(parents=True, exist_ok=True)
    return root
