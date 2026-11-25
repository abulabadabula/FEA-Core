"""Run qualification locally and emit the fixed, source-bound cloud receipts.

Never call this from a build, hosted startup, or a cloud attempt.
"""

import importlib
import json
import os
from importlib.metadata import version
from unittest.mock import patch

from fea_backend.domain.serialization import digest
from fea_backend.solvers.native.cloud_receipt import MANIFEST, source_hashes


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
        "source_hashes": source_hashes(),
    }
    encoded = json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n"
    if len(encoded.encode()) > 524288:
        raise RuntimeError("Qualification receipt exceeds its runtime size budget")
    MANIFEST.write_text(encoded, encoding="utf-8", newline="\n")
    print("Fixed source-bound receipt written:", MANIFEST.name)


if __name__ == "__main__":
    main()
