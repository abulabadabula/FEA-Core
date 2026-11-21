"""Capture reproducible native capabilities, schema drift and read-only legacy hashes."""

import argparse
import importlib.metadata
import json
import platform
import runpy
import sys
from hashlib import sha256
from pathlib import Path

from pydantic import BaseModel

from fea_backend.native_policy import imported_vendor_modules
from fea_backend.solvers.registry import production_registry

ROOT = Path(__file__).resolve().parents[1]
ENGINES = (
    "native-2d",
    "native-plane-2d",
    "native-equal-2d",
    "native-diaphragm-2d",
    "native-body-2d",
    "native-3d",
    "native-shell-3d",
    "native-connected-3d",
)


def hashes(paths):
    return {
        path.relative_to(ROOT.parent).as_posix(): sha256(path.read_bytes()).hexdigest()
        for path in sorted(paths)
        if path.is_file()
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "examples/native-completion/R01/baseline.json",
    )
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Baseline already exists; choose --output to preserve previous evidence")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    registry = production_registry(ENGINES)
    exported = runpy.run_path(str(ROOT / "scripts/export_contracts.py"))
    drift = []
    for name, contract in sorted(exported.items()):
        path = ROOT / f"contracts/{name}.schema.json"
        if isinstance(contract, type) and issubclass(contract, BaseModel) and path.is_file():
            old = json.loads(path.read_bytes())
            current = contract.model_json_schema()
            if old != current:
                drift.append(
                    {
                        "contract": name,
                        "stored_sha256": sha256(path.read_bytes()).hexdigest(),
                        "added_fields": sorted(
                            set(current.get("properties", {})) - set(old.get("properties", {}))
                        ),
                    }
                )
    sources = list((ROOT / "src").rglob("*.py"))
    report = {
        "scope": "Registration self-checks; HTTP/browser/platform acceptance recorded separately",
        "platform": platform.platform(),
        "python": sys.version,
        "versions": {
            name: importlib.metadata.version(name)
            for name in ("fea-backend", "numpy", "scipy", "pytest")
        },
        "capabilities": [
            {
                "descriptor": item.capabilities.model_dump(mode="json"),
                "verification": item.verification.model_dump(mode="json"),
            }
            for item in registry.available()
        ],
        "excluded": [item.model_dump(mode="json") for item in registry.excluded],
        "schema_drift": drift,
        "vendor_modules_imported": imported_vendor_modules(),
        "files_sha256": hashes(
            sources
            + [ROOT / "pyproject.toml", ROOT / "uv.lock"]
            + list((ROOT / "migrations").rglob("*.py"))
            + list((ROOT / "contracts").glob("*.json"))
            + list((ROOT / "examples/canonical").glob("*.json"))
            + [ROOT.parent / "frontend/src/lib/backend/contracts.ts"]
        ),
        "legacy_adapter_sha256": hashes(
            (ROOT / "src/fea_backend/solvers/pynite_adapter").glob("*.py")
        ),
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "available": [x.capabilities.engine for x in registry.available()],
                "excluded": report["excluded"],
                "schema_drift_count": len(drift),
                "vendor_modules_imported": report["vendor_modules_imported"],
            }
        )
    )
    return 0 if len(registry.available()) == len(ENGINES) and not imported_vendor_modules() else 1


if __name__ == "__main__":
    raise SystemExit(main())
