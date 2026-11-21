"""Fail-closed R11-S2 evidence handoff; never rewrites S1 receipts."""

import hashlib
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

backend = Path(__file__).resolve().parents[4]
root = backend.parent
out = Path(__file__).parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(folder, pattern="*"):
    return {p.relative_to(root).as_posix(): sha(p) for p in sorted(folder.rglob(pattern))
            if p.is_file() and "__pycache__" not in p.parts}


def load(path):
    return json.loads(path.read_bytes())


assert not (out / "acceptance.json").exists()
baseline = load(out / "baseline.json")
sources = inventory(backend / "src", "*.py")
assert len(sources) == 293
changed = [n for n, h in baseline["sources"].items() if sources.get(n) != h]
added = sorted(sources.keys() - baseline["sources"].keys())
assert len(changed) == 29 and len(added) == 6
for name, value in baseline["sources"].items():
    if "/solvers/native/" in name and name != "backend/src/fea_backend/solvers/native/advanced3d/common.py":
        assert sources[name] == value, name
    if "/solvers/pynite_adapter/" in name:
        assert sources[name] == value, name
assert inventory(backend / "migrations", "*.py") == baseline["migrations"]
for name, expected in {**baseline["predecessor"], **baseline["locks"]}.items():
    assert sha(root / name) == expected, name
assert sha(root / "docs/GUI_PLAN.zh-CN.en.md") == baseline["gui_plan_sha256"]
frontend = inventory(root / "frontend/src")
front_changes = [n for n, h in baseline["frontend"].items() if frontend.get(n) != h]
assert set(front_changes) == {"frontend/src/lib/backend/api.ts", "frontend/src/lib/backend/contracts.ts"}
assert frontend.keys() == baseline["frontend"].keys()
for name, expected in baseline["tests"].items():
    if name != "backend/tests/evidence.py":
        assert sha(root / name) == expected, name


def verify_native(path, count):
    value = load(path)
    assert value["exit_code"] == 0 and value["native_policy_gate_passed"]
    assert value["frozen_source"] and not value["vendor_modules_imported"]
    assert not value["not_run"] and not value["collection_errors"]
    assert len(value["selected"]) == len(value["outcomes"]) == count
    assert set(value["outcomes"].values()) == {"passed"}
    assert value["source_sha256"] == value["source_sha256_at_end"]
    assert {"backend/" + k: v for k, v in value["source_sha256"].items()} == sources
    return value


ordinary = verify_native(out / "ordinary-native.json", 2298)
assert len(ordinary["deselected"]) == 5
assert len(ordinary["legacy_files_excluded_before_import"]) == 7
cases = ET.parse(out / "ordinary.xml").getroot().findall(".//testcase")
assert len(cases) == 2298
assert not any(c.find(t) is not None for c in cases for t in ("failure", "error", "skipped"))
pg = {}
nodes = set()
for name, count in (("pg-modal-final", 12), ("pg-recovery-round2", 1), ("pg-static-regression", 26), ("pg-mesh-round2", 2)):
    folder = out / name
    result = load(folder / "result.json")
    assert result["exit_code"] == 0 and not result["timed_out"] and result["stopped_after_tests"]
    assert result["test_timeout_seconds"] == 300
    assert result["test_totals"] == dict(tests=count, failures=0, errors=0, skipped=0)
    native = verify_native(folder / "native-profile.json", count)
    assert not nodes.intersection(native["selected"])
    nodes.update(native["selected"])
    pg[name] = dict(tests=count, native_sha256=sha(folder / "native-profile.json"), junit_sha256=sha(folder / "pytest.xml"), runner=result)
assert len(nodes) == 41
assert "ℹ pass 130" in (out / "frontend-check.log").read_text(encoding="utf-8")
assert "ℹ fail 0" in (out / "frontend-check.log").read_text(encoding="utf-8")
assert "built in" in (out / "frontend-check.log").read_text(encoding="utf-8")
for name in ("mypy-win32-final", "mypy-linux-final"):
    assert "Success: no issues found in 293 source files" in (out / f"{name}.log").read_text()
assert "All checks passed!" in (out / "ruff-final.log").read_text()
assert "487 files already formatted" in (out / "format-final-all.log").read_text()
assert "Checked 288 actual web contract types" in (out / "web-types-check.log").read_text()
assert len(list((backend / "contracts").glob("*.json"))) == 241
installed = load(out / "installed-audit-final.json")
assert installed["status"] == "passed" and installed["source_count"] == 293
assert len(installed["distributions"]) == 34 and not installed["vendor_modules_imported"]
assert {"backend/src/" + n: h for n, h in installed["sources"].items()} == sources
assert sha(root / installed["wheel"]) == installed["wheel_sha256"]
assert load(out / "migrations-audit.json")["count"] == 13
proofs = [load(p) for p in out.glob("installed-worker-*.json")]
proofs = [p for p in proofs if p["result"]["header"]["normalization"]["implementation_hash"] == installed["runtime_source_hash"]]
assert len(proofs) == 1
proof = proofs[0]
assert ".venv-native" in proof["command"][0]
assert proof["result"]["schema_version"] == "fea-modal-result-set/1"
expected = [math.sqrt(k / 1000) / (2 * math.pi) for k in (3 * 200e9 * 4e-6 / 27, 3 * 200e9 * 8e-6 / 27, 200e9 * 0.01 / 3)]
observations = []
for mode, value in zip(proof["result"]["header"]["normalization"]["summary"]["modes"], expected, strict=True):
    assert math.isclose(mode["frequency_hz"], value, rel_tol=1e-10)
    observations.append(dict(mode_id=mode["mode_id"], observed_hz=mode["frequency_hz"], expected_hz=value, absolute_error_hz=abs(mode["frequency_hz"] - value)))
receipt = dict(
    step="R11", status="PARTIAL", subphase="R11-S2", backend_status="READY_FOR_REVIEW",
    minimum_ui_ready=False, actual_browser_run=False,
    scope="Windows/local opt-in modal backend: existing PG plan/queue/isolated child/independent quality/fenced publication/typed queries/SDK/recovery",
    verified_at=datetime.now(UTC).isoformat(), platform=sys.platform,
    ordinary=dict(passed=2298, deselected=ordinary["deselected"], duration_seconds=440.10, frozen_source=True, vendor_imports=[], manifest_sha256=sha(out / "ordinary-native.json")),
    frontend=dict(passed=130, failed=0, local_build=True, log_sha256=sha(out / "frontend-check.log")),
    postgres=dict(passed=41, distinct_nodes=41, profiles=pg, combined_run=False),
    installed=installed, numerical_observations=observations,
    checks=dict(mypy_win32_sources=293, mypy_linux_target_sources=293, executed_linux=False, formatted_files=487, public_contract_jsons=241, web_types=288, migrations=13),
    limits=dict(default_reduced_dofs=600, maximum_reduced_dofs=1200, physical_dofs=6000, modes=256, elements=2000, static_cases=32, shape_page_rows=1000, response_bytes=1048576),
    change_inventory=dict(existing_app_files=changed, added_app_files=added, frontend_sources=front_changes),
    preservation=dict(predecessor_files=len(baseline["predecessor"]), prior_s1_replay_files=15, vendor_interfaces=True, numerical_math=True, locks=True, migrations=True, user_gui_plan=True),
    retained_rounds="pg-index-handoff.json; earlier passes/failed profiles are not merged into the 41 current-source tests",
    not_run=["minimum modal request/result UI and browser", "full interactive/animated modal UI", "modal CSV/JSON export", "actual Linux", "sparse/engineering-scale or indefinite soak", "cloud/production deployment/real-user cutover", "full G1 milestone qualification"],
    next_step="R11-S3 minimum mass/modal request and result table, required history integration and actual browser acceptance",
)
(out / "acceptance.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
(out / "final-source.json").write_text(json.dumps(sources, indent=2) + "\n", encoding="utf-8")
(out / "final-inputs.json").write_text(json.dumps(dict(sources=sources, frontend=frontend, contracts=inventory(backend / "contracts", "*.json"), migrations=baseline["migrations"], locks=baseline["locks"]), indent=2) + "\n", encoding="utf-8")
with (root / "plans/native-completion-2026-11-01/development-log.md").open("a", encoding="utf-8") as stream:
    stream.write("\n## 2026-11-06 — R11-S2 verification and partial handoff\n\n"
        "Implemented opt-in startup-verified native-modal-3d through the existing frozen PG plan, "
        "queue/lease/fence, Windows child, independent quality and atomic publisher. Typed modal "
        "header/result/NPY shapes, bounded scoped queries, Python/web clients, generic manifest/"
        "tombstone and backup/restore are real. No static ResultBundle masquerade or second queue. "
        "Physical kernels/limits remain unchanged; source hashing excludes packaged migration "
        "copies and all13 migrations are audited separately. CLI init and bounded telemetry "
        "recognize the engine.\n\n"
        "Final frozen293-source wheel/environment passes2298 complete ordinary native in440.10s, "
        "130 frontend tests/build, strict win32/Linux type targets,487-file lint/format,241 JSONs/"
        "288 web types. Four independently green current-source PG17.11 profiles pass41 distinct "
        "tests: modal12, restore1, static regression26, generated spatial mesh/policy rejection2. "
        "Actual noneditable installed Worker and TCP SDK are exercised; source/wheel/install "
        "match293 files/13 migrations/34 distributions with no vendor imports/packages.\n\n"
        "Preserved all initial failures: incomplete canonical fixture, static-only plan repository "
        "guard, wrong-tenant credential assumption, missing modal backup enum and attempted mesh "
        "compiler-policy override. Fixed each cause or made the correct refusal explicit; "
        "no tolerance/resource/support/mass relaxation. The positive generated mesh already owns "
        "spatial MPC. Strengthened fault callbacks and exact OUTPUT_LIMIT/ADVANCED_INSTABILITY "
        "checks pass. Earlier rounds remain separate from final41. Added validated S2 replay "
        "namespaces after finding15 S1 replay outputs would collide. All2334 predecessor files, "
        "vendor interfaces, locks and user GUI-plan bytes remain unchanged.\n\n"
        "Selected R11-S2 Windows backend READY_FOR_REVIEW; R11 overall PARTIAL. Next R11-S3 "
        "minimum mass/modal request/results UI and actual browser/history workflow; R12 full UI "
        "later. No actual Linux/sparse scale/cloud/full G1/deployment/commit/push/agent claim.\n")
documents = [backend / "README.md", backend / "implementation-status.md", backend / "docs/modal-production.md", backend / "docs/modal-quality.md", backend / "docs/native-advanced-3d.md",
    root / "plans/native-completion-2026-11-01/EXECUTION_STATUS.md", root / "plans/native-completion-2026-11-01/development-log.md", root / "plans/native-completion-2026-11-01/implementation-notes/R11.md", root / "plans/native-completion-2026-11-01/implementation-notes/R11-S2.md"]
checksums = inventory(out)
checksums.update({p.relative_to(root).as_posix(): sha(p) for p in documents})
checksums[installed["wheel"]] = installed["wheel_sha256"]
(out / "artifact-checksums.json").write_text(json.dumps(checksums, indent=2) + "\n", encoding="utf-8")
print(json.dumps(dict(status="PARTIAL", backend="READY_FOR_REVIEW", ordinary=2298, frontend=130, pg=41, pg_profiles=4, artifacts=len(checksums), preserved=len(baseline["predecessor"]))))
