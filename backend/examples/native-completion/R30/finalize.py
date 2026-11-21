"""Audit S1 delivery without changing prior receipts or granting full G1."""
import hashlib
import json
import zipfile
from pathlib import Path
from xml.etree import ElementTree

backend = Path(__file__).resolve().parents[3]
root = backend.parent
out = Path(__file__).parent
def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
baseline, frozen = read(out/"baseline.json"), read(out/"frozen-inputs.json")
for group in ("backend", "frontend", "contracts", "migrations", "locks"):
    assert baseline[group] == frozen[group], group
for group, values in frozen.items():
    for name, expected in values.items(): assert sha(root/name) == expected, (group,name)
previous = read(out/"predecessor-audit.json")
current_previous = {p.relative_to(root).as_posix() for folder in (backend/"examples/native-completion").glob("R[0-9][0-9]")
                    if folder.name!="R30" for p in folder.rglob("*")
                    if p.is_file() and "__pycache__" not in p.parts}
assert current_previous==set(previous), "No new replay output may enter historical step directories"
for name,expected in previous.items(): assert sha(root/name)==expected, name
assert sha(root/"docs/GUI_PLAN.zh-CN.en.md")==baseline["user_gui_plan"]
integration_inputs=read(out/"frozen-inputs-integration.json")
fix=read(out/"gate-fix-inputs.json")
expected_changes={item["path"] for item in fix["changes"]}
actual_changes={name for group,items in frozen.items() for name,value in items.items()
                if integration_inputs[group].get(name)!=value}
assert actual_changes==expected_changes=={
    "backend/scripts/check_milestone.py", "backend/tests/reliability/test_milestone_gate.py"}
assert sha(out/"drivers/check_milestone-before.py.txt")==integration_inputs["scripts"]["backend/scripts/check_milestone.py"]
assert sha(out/"drivers/test_milestone_gate-before.py.txt")==integration_inputs["drivers"]["backend/tests/reliability/test_milestone_gate.py"]
milestone = read(out/"milestone.json")
assert milestone["status"]=="READY_FOR_REVIEW" and not milestone["full_g1_release_allowed"]
assert milestone["g1_l_overall"]==milestone["g1_r_overall"]=="PARTIAL"
assert read(out/"milestone-exit.json")["exit_code"]==0
assert read(out/"full-g1-exit.json")["exit_code"]==2
assert read(out/"incomplete-check-exit.json")["exit_code"]==2
ordinary = read(out/"ordinary-final-native.json")
collection = read(out/"collection-native.json")
assert ordinary["selected"]==collection["selected"]
assert ordinary["totals"]==dict(passed=2225,failed=0,error=0,skipped=0)
assert len(ordinary["deselected"])==5 and len(ordinary["legacy_files_excluded_before_import"])==7
assert ordinary["vendor_modules_imported"]==[] and ordinary["native_policy_gate_passed"]
frontend = read(out/"frontend-runner.json")
assert frontend["exit_code"]==0 and frontend["passed"]==frontend["tests"]==128 and frontend["build_passed"]
installed=read(out/"dependencies-installed.json")
assert len(installed["source_sha256"])==283 and len(installed["migrations_sha256"])==13
assert len(installed["distributions"])==34 and installed["migration_head"]=="0012_result_exports"
for target in ("win32","linux"):
    assert "Success: no issues found in 283 source files" in (out/f"mypy-{target}.log").read_text()
assert "All checks passed!" in (out/"ruff-final.log").read_text()
assert "Checked 266" in (out/"web-types-check.log").read_text()

profile=read(out/"profile.json")
runs=read(out/"runs.json")
postgres, unique, count = {}, set(), 0
for label,spec in runs.items():
    if spec["kind"]!="postgres": continue
    receipt=read(root/spec["runner"])
    native=read(root/spec["native"])
    assert receipt["exit_code"]==0 and receipt["stopped_after_tests"] and not receipt["database_data_retained"]
    assert receipt["database_data_cleanup"]=="removed_after_success"
    assert not native["not_run"] and set(native["outcomes"].values())=={"passed"}
    cases=len(native["selected"])
    count+=cases
    unique.update(native["selected"])
    seconds=sum(float(s.attrib["time"]) for s in ElementTree.parse(root/spec["junit"]).iter("testsuite"))
    postgres[label]=dict(tests=cases,seconds=seconds,receipt=spec["runner"],selection=spec["native"])
assert len(postgres)==17
numerical=[]
for label,name in profile["browser_receipts"].items():
    receipt=read(root/name)
    assert receipt["status"]=="passed" and receipt["external"]==receipt["pageErrors"]==[]
    if "float64_check" in receipt:
        check = dict(receipt=name,**receipt["float64_check"])
        if "unit" not in check:
            check["unit"] = {"nodal_rotation":"rad", "constraint_force":"N", "story_force":"N"}[check["field"]]
        numerical.append(check)
    for observation in receipt.get("observations",[]):
        if "float64UY" in observation:
            numerical.append(dict(receipt=name,field="nodal_translation",component="UY",unit="m",
                expected=observation["expected"],actual=observation["float64UY"],
                absolute_error=abs(observation["expected"]-observation["float64UY"])))
assert len(profile["browser_receipts"])==21
benchmark=read(out/"benchmark.json")
assert len(benchmark["observations"])==6 and benchmark["concurrency"]==2
assert all(item["absolute_error"]<=1e-12 for item in benchmark["observations"])
assert benchmark["source_sha256"]==ordinary["source_sha256"]
assert benchmark["lock_sha256"]==ordinary["lock_sha256"]
assert benchmark["script_sha256"]==sha(backend/"scripts/benchmark_runtime.py")
delivery=read(out/"delivery.json")
for item in (delivery["wheel"],delivery["frontend"]): assert sha(root/item["path"])==item["sha256"]
requirements=backend/delivery["dependencies"]["path"]
assert sha(requirements)==delivery["dependencies"]["sha256"]
assert delivery["dependencies"]["matches_installed_environment"] and delivery["dependencies"]["active_windows_packages"]==33
with zipfile.ZipFile(root/delivery["frontend"]["path"]) as archive:
    assert {name:hashlib.sha256(archive.read(name)).hexdigest() for name in archive.namelist()}==delivery["frontend"]["files"]
delivery["review_status"]="READY_FOR_REVIEW"
delivery["milestone_sha256"]=sha(out/"milestone.json")
delivery["integration_inputs_sha256"]=sha(out/"frozen-inputs-integration.json")
delivery["inputs_sha256"]=sha(out/"frozen-inputs.json")
delivery["profile_sha256"]=sha(out/"profile.json")
delivery["included"]="verified wheel, static frontend ZIP and hash-pinned base+SDK requirements; no environment, database or credential configuration"
(out/"delivery.json").write_text(json.dumps(delivery,indent=2)+"\n",encoding="utf-8")
acceptance=dict(step="R30",milestone="S1-Windows-local-static",date="2026-11-06",status="PARTIAL",
    windows_s1_status="READY_FOR_REVIEW",full_g1_release_allowed=False,
    gates=milestone,ordinary=dict(passed=2225,deselected=5,legacy_files_excluded_before_import=7,
        seconds=read(out/"ordinary-final-runner.json")["elapsed_seconds"],complete_current_profile=True,
        initial_complete_run=2223,initial_run_retained=True,tool_parser_regressions_added=2),
    frontend=dict(passed=128,build=True,browser_receipts=21),
    postgres=dict(profiles=postgres,executions=count,unique_nodes=len(unique),complete_root=False),
    installation=dict(sources=283,migrations=13,head="0012_result_exports",distributions=34,noneditable=True),
    numerical_checks=numerical,benchmark=dict(samples=6,concurrency=2,p95_ms=benchmark["p95_ms"],sla=None),
    preserved_predecessor_files=len(previous),preserved_R24_files=len(baseline["predecessor"]),
    application_frontend_numerical_sources_unchanged=True,locks_unchanged=True,
    delivery="delivery.json",not_run=profile["excluded"],
    next="Actual Linux prerequisites when available; independently scoped Windows R11 can follow the default plan",
    tool_input_revisions="gate-fix-inputs.json; integration inputs preserved separately; runtime sources unchanged",
    failed_rounds="Retain profiles/*/round-* and setup-first.json; never replace earlier JUnit")
(out/"acceptance.json").write_text(json.dumps(acceptance,indent=2)+"\n",encoding="utf-8")
docs=["plans/native-completion-2026-11-01/EXECUTION_STATUS.md",
      "plans/native-completion-2026-11-01/implementation-notes/R30.md",
      "plans/native-completion-2026-11-01/development-log.md", "backend/docs/release/README.md",
      "backend/docs/release/S1-Windows-local.md", "backend/docs/release/matrix.md",
      "backend/docs/runtime.md","backend/implementation-status.md","backend/README.md","frontend/README.md",
      "backend/DevelopmentPlan.md","README.md"]
(out/"review-docs-sha256.json").write_text(json.dumps({name:sha(root/name) for name in docs},indent=2)+"\n",encoding="utf-8")
artifacts={p.relative_to(out).as_posix():sha(p) for p in sorted(out.rglob("*"))
           if p.is_file() and "__pycache__" not in p.parts and p.name not in {"artifact-sha256.json","finalize.log"}}
(out/"artifact-sha256.json").write_text(json.dumps(artifacts,indent=2)+"\n",encoding="utf-8")
print(json.dumps(dict(status="PARTIAL",windows_s1_status="READY_FOR_REVIEW",ordinary=2225,frontend=128,
    postgres=count,postgres_unique_nodes=len(unique),browser_receipts=21,artifacts=len(artifacts),
    preserved_predecessor_files=len(previous),full_g1_release_allowed=False)))
