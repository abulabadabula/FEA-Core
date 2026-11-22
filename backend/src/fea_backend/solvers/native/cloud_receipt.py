"""Fixed local qualification evidence; hosted registration never runs analytical fixtures."""

import json
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path
from typing import Any

from fea_backend.domain.planning import VerificationReceipt
from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError
from fea_backend.solvers.base import SolverAdapter
from fea_backend.solvers.registry import capabilities_hash

MANIFEST = Path(__file__).with_name("cloud_receipt.json")


def source_hashes() -> dict[str, str]:
    root = Path(__file__).resolve().parents[2]
    return {
        p.relative_to(root).as_posix(): digest(p.read_text(encoding="utf-8").encode())
        for p in sorted(root.rglob("*.py"))
        if "_migrations" not in p.relative_to(root).parts
    }


@lru_cache(maxsize=1)
def manifest() -> dict[str, Any]:
    try:
        data = MANIFEST.read_bytes()
        if len(data) > 524288:
            raise ValueError("Bounded manifest required")
        value = json.loads(data)
        if (
            value["schema"] != "fea-cloud-verification/1"
            or value["engine"] != "native-2d"
            or value["generated_locally"] is not True
            or value["source_hashes"] != source_hashes()
            or any(version(name) != pin for name, pin in value["dependencies"].items())
            or set(value["dependencies"]) != {"fea-backend", "numpy", "scipy"}
        ):
            raise ValueError("Local qualification does not match installed code")
        report = value["report"]
        if value["receipt"]["evidence_hash"] != digest(
            json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ):
            raise ValueError("Qualification evidence differs")
        return dict(value)
    except (OSError, ValueError, KeyError, TypeError):
        raise BackendError(
            "CAPABILITY_VERIFICATION_FAILED", "Local cloud qualification missing or stale"
        ) from None


def verify_offline(adapter: SolverAdapter) -> VerificationReceipt:
    receipt = VerificationReceipt.model_validate(manifest()["receipt"])
    caps = adapter.capabilities()
    if receipt.capabilities_hash != capabilities_hash(caps) or set(receipt.rule_ids) != {
        r.rule_id for r in caps.verified_rules
    }:
        raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Installed capabilities differ")
    return receipt
