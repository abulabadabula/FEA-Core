"""Run qualification locally and emit the fixed, source-bound cloud receipts.

Never call this from a build, hosted startup, or a cloud attempt.
"""

import importlib
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from importlib.metadata import version
from unittest.mock import patch

from fea_backend.domain.serialization import digest
from fea_backend.solvers.native.cloud_receipt import MANIFEST, source_hashes


def qualify_pdelta() -> dict[str, str]:
    """Reuse the independent beam-column and instability checks from the local suite."""
    import pytest

    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from tests import evidence as evidence_paths

    with TemporaryDirectory(prefix="fea-pdelta-qualification-") as directory:
        evidence = Path(directory)
        with patch.object(evidence_paths, "completion_evidence", return_value=evidence):
            result = pytest.main(["-q", str(root / "tests/numerical/native3d/test_pdelta_qualification.py")])
        if result != 0:
            raise RuntimeError("P-Delta numerical qualification failed")
        report = {}
        for name, pattern, count in (
            ("beam_column", "beam-column-*.json", 8),
            ("axial", "axial-scale-*.json", 2),
            ("buckling_refusal", "weak-axis-refusal-*.json", 2),
        ):
            records = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(evidence.glob(pattern))]
            if len(records) != count:
                raise RuntimeError("P-Delta qualification evidence is incomplete")
            for item in records:
                item.pop("seconds", None)
            report[name] = records
    document = json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return {"suite_version": "pdelta-eb-closed-form/1", "evidence_hash": digest(document.encode()),
            "evidence_json": document}


def main() -> None:
    if os.environ.get("VERCEL") == "1" or os.environ.get("VERCEL_ENV"):
        raise RuntimeError("Qualification is local only")
    specs = (
        ("native-2d", "adapter", "NativeAdapter", "verification"),
        ("native-3d", "frame3d.adapter", "Native3DAdapter", "frame3d.verification"),
        ("native-shell-3d", "shell.adapter", "NativeShellAdapter", "shell.verification"),
        (
            "native-connected-3d",
            "connected3d.adapter",
            "NativeConnected3DAdapter",
            "connected3d.verification",
        ),
    )
    records = {}
    specs = (
        *specs,
        ("native-modal-3d", "modal.adapter", "NativeModalAdapter", "modal.verification"),
    )
    for engine, adapter_module, adapter_class, verification in specs:
        adapter = getattr(
            importlib.import_module("fea_backend.solvers.native." + adapter_module), adapter_class
        )()
        suite = importlib.import_module("fea_backend.solvers.native." + verification)
        evidence = {}

        def capture(data: bytes, evidence: dict[str, bytes] = evidence) -> str:
            fingerprint = digest(data)
            if data.startswith((b"{", b"[")):
                evidence[fingerprint] = data
            return fingerprint

        with patch.object(suite, "digest", capture):
            receipt = suite.verify(adapter)
        report = evidence[receipt.evidence_hash].decode("utf-8")
        json.loads(report)
        records[engine] = {"receipt": receipt.model_dump(mode="json"), "evidence_json": report}
        print(engine, receipt.suite_version, "qualified locally")
    primary = records.pop("native-2d")
    modal = records.pop("native-modal-3d")
    value = {
        "schema": "fea-cloud-verification/1",
        "engine": "native-2d",
        "generated_locally": True,
        "qualification_platform": (
            "operator-local; hosted startup and attempts never execute verification fixtures"
        ),
        "dependencies": {name: version(name) for name in ("fea-backend", "numpy", "scipy")},
        "receipt": primary["receipt"],
        "report": json.loads(primary["evidence_json"]),
        "spatial": records,
        "modal": modal,
        "pdelta": qualify_pdelta(),
        "source_hashes": source_hashes(),
    }
    encoded = json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n"
    if len(encoded.encode()) > 524288:
        raise RuntimeError("Qualification receipt exceeds its runtime size budget")
    MANIFEST.write_text(encoded, encoding="utf-8", newline="\n")
    print("Fixed source-bound receipt written:", MANIFEST.name)


if __name__ == "__main__":
    main()
