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
SPATIAL_ENGINES = {"native-3d", "native-shell-3d", "native-connected-3d"}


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
        if set(value.get("spatial", {})) != SPATIAL_ENGINES:
            raise ValueError("Spatial qualification missing")
        for record in (*value["spatial"].values(), value["modal"]):
            if record["receipt"]["evidence_hash"] != digest(record["evidence_json"].encode()):
                raise ValueError("Spatial qualification evidence differs")
            json.loads(record["evidence_json"])
        pdelta = value.get("pdelta")
        if pdelta is not None:
            evidence = pdelta["evidence_json"]
            report = json.loads(evidence)
            if (
                pdelta["suite_version"] != "pdelta-eb-closed-form/1"
                or pdelta["evidence_hash"] != digest(evidence.encode())
                or set(report) != {"beam_column", "axial", "buckling_refusal"}
                or tuple(map(len, (report["beam_column"], report["axial"], report["buckling_refusal"]))) != (8, 2, 2)
            ):
                raise ValueError("P-Delta qualification evidence differs")
        return dict(value)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise BackendError(
            "CAPABILITY_VERIFICATION_FAILED", "Local cloud qualification missing or stale"
        ) from None


def verify_offline(adapter: SolverAdapter) -> VerificationReceipt:
    caps = adapter.capabilities()
    fixed = manifest()
    if caps.engine == "native-2d":
        value = fixed["receipt"]
    elif caps.engine in SPATIAL_ENGINES:
        value = fixed["spatial"][caps.engine]["receipt"]
    elif caps.engine == "native-modal-3d":
        value = fixed["modal"]["receipt"]
    else:
        raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Unqualified cloud engine")
    receipt = VerificationReceipt.model_validate(value)
    if receipt.capabilities_hash != capabilities_hash(caps) or set(receipt.rule_ids) != {
        r.rule_id for r in caps.verified_rules
    }:
        raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Installed capabilities differ")
    return receipt
