"""Operator LOCAL-ONLY qualification generator. Never part of a hosted build command."""
import json
import os
from importlib.metadata import version
from pathlib import Path

if os.environ.get("VERCEL") == "1":
    raise SystemExit("Qualification is forbidden on hosted servers")
for variable in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[variable] = "1"

from fea_backend.domain.serialization import digest
from fea_backend.domain.planning import VerificationReceipt
from fea_backend.solvers.native.adapter import NativeAdapter
from fea_backend.solvers.native.cloud_receipt import MANIFEST, source_hashes
from fea_backend.solvers.native.verification import verification_report, SUITE_VERSION
from fea_backend.solvers.registry import capabilities_hash

adapter = NativeAdapter()
report = verification_report(adapter)
receipt = VerificationReceipt(capabilities_hash=capabilities_hash(adapter.capabilities()),
    rule_ids=tuple(r.rule_id for r in adapter.capabilities().verified_rules),
    suite_version=SUITE_VERSION,
    evidence_hash=digest(json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()))
value = {"schema":"fea-cloud-verification/1", "engine":"native-2d", "generated_locally":True,
         "qualification_platform":"operator-local; Linux numerical acceptance remains manual",
         "dependencies":{name:version(name) for name in ("fea-backend","numpy","scipy")},
         "source_hashes":source_hashes(), "report":report, "receipt":receipt.model_dump(mode="json")}
MANIFEST.write_text(json.dumps(value, sort_keys=True, indent=2)+"\n", encoding="utf-8")
print("Local cloud verification receipt generated:", MANIFEST.name)
