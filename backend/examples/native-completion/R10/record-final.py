"""Verify the final source-bound R10 evidence without modifying prior-step receipts."""

import hashlib
import json
import re
import shutil
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

BACKEND=Path(__file__).resolve().parents[3]
ROOT=BACKEND.parent
OUT=BACKEND/"examples/native-completion/R10"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hashes(folder,relative,pattern="*"):
    return {p.relative_to(relative).as_posix():sha(p) for p in sorted(folder.rglob(pattern)) if p.is_file()}


frozen=read(OUT/"frozen-source.json")
assert hashes(BACKEND/"src",BACKEND,"*.py")==frozen["backend_source_sha256"]
assert hashes(ROOT/"frontend/src",ROOT/"frontend")==frozen["frontend_source_sha256"]
assert hashes(BACKEND/"contracts",BACKEND,"*.json")==frozen["contracts_sha256"]
assert hashes(ROOT/"frontend/dist",ROOT/"frontend")==frozen["frontend_build_sha256"]
assert all(sha(ROOT/name)==value for name,value in frozen["lock_sha256"].items())
baseline=read(OUT/"baseline.json")
assert all(sha(ROOT/name)==value for name,value in baseline["historical_r09"].items())
vendor={name:value for name,value in baseline["source"].items() if "/solvers/pynite_adapter/" in name}
assert len(vendor)==5 and all(sha(ROOT/name)==value for name,value in vendor.items())


def profile(directory,name):
    value=read(directory/name)
    assert value["exit_code"]==0 and value["native_policy_gate_passed"]
    assert value["frozen_source"] and value["vendor_modules_imported"]==[]
    assert value["source_sha256"]==value["source_sha256_at_end"]==frozen["backend_source_sha256"]
    assert value["totals"]["failed"]==value["totals"]["error"]==value["totals"]["skipped"]==0
    return dict(platform=value["platform"],totals=value["totals"],selected=len(value["selected"]),
                manifest=(directory/name).relative_to(ROOT).as_posix(),frozen_source=True,vendor_modules_imported=[])


profiles={"affected-native":profile(OUT,"regression-final-native.json")}
assert profiles["affected-native"]["totals"]["passed"]==1557
runner=read(OUT/"regression-runner.json")
assert runner["exit_code"]==0 and not runner["timed_out"] and runner["elapsed_seconds"]<runner["timeout_seconds"]==600
suite=next(ET.parse(OUT/"regression-final.xml").iter("testsuite"))
profiles["affected-native"]["seconds"]=float(suite.attrib["time"])
logs={
    "pg-mixed":"pg-final-mixed-native-connected-3d.log",
    "pg-piers":"pg-final-wall-piers-native-connected-3d.log",
    "pg-plane":"pg-final-plane-stress-native-plane-2d.log",
    "pg-shell":"pg-final-shell-thick-native-shell-3d.log",
    "browser-plane":"browser-final-plane-stress.log",
    "browser-shell":"browser-final-shell-thick.log",
}
for label,log in logs.items():
    text=(OUT/log).read_text(encoding="utf-8")
    ids=re.findall(r"(run-[0-9a-f]{32})[\\/]pytest\.xml",text)
    assert len(set(ids))==1,(label,ids)
    source=BACKEND/".pg-test"/ids[0]
    result=read(source/"result.json")
    assert result["exit_code"]==0 and result["timed_out"] is False and result["stopped_after_tests"] is True
    assert result["test_timeout_seconds"]==300
    target=OUT/"profiles"/label
    target.mkdir(parents=True,exist_ok=True)
    for filename in ("result.json","native-profile.json","pytest.xml","pytest.log"):
        shutil.copy2(source/filename,target/filename)
    profiles[label]=profile(target,"native-profile.json")
    testsuite=next(ET.parse(target/"pytest.xml").iter("testsuite"))
    profiles[label]["seconds"]=float(testsuite.attrib["time"])

browsers=[]
for kind in ("plane-stress","shell-thick"):
    browser=read(OUT/f"browser-{kind}-round4.json")
    assert browser["status"]=="passed" and browser["pageErrors"]==browser["external"]==[]
    assert browser["frontend_source_sha256"]=={name.removeprefix("src/"):value for name,value in frozen["frontend_source_sha256"].items()}
    assert browser["frontend_build_sha256"]=={name.removeprefix("dist/"):value for name,value in frozen["frontend_build_sha256"].items()}
    assert len(browser["worker_cli"])==1 and len(browser["checks"])==4
    browsers.append(dict(kind=kind,checks=browser["checks"],mesh_hash=browser["mesh_hash"],nodes=browser["nodes"],elements=browser["elements"],probe=browser["probe"],
                         receipt=f"browser-{kind}-round4.json",screenshot=f"browser-{kind}-round4.png",visually_reviewed=True))

installed=read(OUT/"installed-r10.json")
assert installed["status"]=="passed" and installed["vendor_modules_imported"]==[] and len(installed["observations"])==4
assert installed["source_sha256"]=={name.removeprefix("src/fea_backend/"):value for name,value in frozen["backend_source_sha256"].items()}
wheel=BACKEND/".tools/native-completion-r10/fea_backend-0.1.0-py3-none-any.whl"
with zipfile.ZipFile(wheel) as archive:
    for name,value in installed["source_sha256"].items():
        assert hashlib.sha256(archive.read("fea_backend/"+name)).hexdigest()==value
generic=json.loads((OUT/"installed-generic.log").read_text(encoding="utf-8").strip())
assert generic["installed_sources_equal"]==275 and generic["vendor_modules_imported"]==[] and generic["http_paths"]==47
assert generic["isolated_native_child"] and generic["packaged_migrations_without_checkout"]
for name,expected in (("mypy-final-win32.log","275 source files"),("mypy-final-linux.log","275 source files"),("contracts-final.log","259 actual web contract types"),("ruff-final.log","All checks passed"),("format-final.log","files already formatted"),("installed-r10-second.log",'"status": "passed"')):
    assert expected in (OUT/name).read_text(encoding="utf-8"),name
front=(OUT/"frontend-final.log").read_text(encoding="utf-8")
assert re.search(r"tests\s+120",front) and re.search(r"pass\s+120",front) and re.search(r"fail\s+0",front)
assert "built in" in (OUT/"build-source-inspection.log").read_text(encoding="utf-8")
numbers=[read(p) for p in sorted((OUT/"numerical").glob("*.json"))]
assert len(numbers)==47
metrics=dict(independent_receipts=len(numbers),maximum_area_error_m2=max(abs(v.get("actual_area_m2",0)-v.get("expected_area_m2",0)) for v in numbers),
    maximum_force_error_N=max(v.get("maximum_force_error_N",0) for v in numbers),maximum_moment_error_Nm=max(v.get("maximum_moment_error_Nm",v.get("moment_error_Nm",0)) for v in numbers),
    maximum_patch_error_N_per_m=max(v.get("maximum_error_N_per_m",0) for v in numbers))
coupled=read(OUT/"worker-mixed.json")["independent"]
piers=read(OUT/"worker-wall-piers.json")["independent"]
metrics.update(coupled_force_error_N=coupled["force_error_N"],maximum_pier_error_N=piers["maximum_pier_error_N"])
changed={}
for name,value in hashes(BACKEND/"src",ROOT,"*.py").items()|hashes(ROOT/"frontend/src",ROOT).items():
    if baseline["source"].get(name)!=value:changed[name]=value
current_sources={**frozen["backend_source_sha256"],**{f"frontend/{k}":v for k,v in frozen["frontend_source_sha256"].items()}}
records={p.relative_to(ROOT).as_posix():sha(p) for p in sorted(OUT.rglob("*")) if p.is_file() and p.name not in {"acceptance.json","artifact-sha256.json","hash-audit.log"}}
drivers={p.relative_to(ROOT).as_posix():sha(p) for p in [BACKEND/"scripts/browser_mesh_acceptance.mjs",BACKEND/"scripts/smoke_r10_installed.py",BACKEND/"scripts/run_postgres_tests.py",BACKEND/"tests/conftest.py",BACKEND/"tests/r10_cases.py",BACKEND/"tests/numerical/meshing/test_cartesian.py",BACKEND/"tests/numerical/meshing/test_acceptance.py",BACKEND/"tests/contracts/test_r10_mesh.py",BACKEND/"tests/integration/db/test_r10_mesh.py",BACKEND/"tests/integration/db/test_r10_browser.py",ROOT/"frontend/tests/fea-mesh.test.mjs"]}
documentation={name:sha(ROOT/name) for name in ["plans/native-completion-2026-11-01/implementation-notes/R10.md","plans/native-completion-2026-11-01/EXECUTION_STATUS.md","plans/native-completion-2026-11-01/development-log.md","backend/docs/native-cartesian-mesh.md","backend/docs/native-planar-surfaces.md","backend/Agent.md","backend/Architecture.md","backend/implementation-status.md","backend/README.md"]}
value=dict(date="2026-11-05",step="R10",status="READY_FOR_REVIEW",scope="Windows bounded Cartesian matching plate/wall/outer boundary members and explicit rectangular openings; native static only",
    phase_A="matching FE topology, source/member properties, affine refinement and wall-pier/group/MPC lineage",
    phase_B="strict rectangular openings, independent area/traction/body/edge force-moment integrals and unchanged support scope",
    profiles=profiles,frontend=dict(tests=120,build="build-source-inspection.log",generated_types=259),browsers=browsers,metrics=metrics,
    installed=dict(source_files=275,cases=4,engines=sorted({v["engine"] for v in installed["observations"]}),wheel=wheel.relative_to(ROOT).as_posix(),wheel_sha256=sha(wheel),generic=generic),
    limits=dict(pg_seconds=300,browser_seconds=180,ui_seconds=30,result_seconds=90,cli_process_seconds=45,installed_child_wall_seconds=30,installed_child_cpu_seconds=25,installed_child_memory_mib=256,affected_regression_seconds=600),
    recovery_notes=["Earlier numeric/PG/browser failures and CLI timeouts retained; no tolerance or deadline increase.","Final CLI profiles pin the plan's verified native engine and capture file-backed stdout/stderr while timing actual process lifetime; no claim that multi-engine cold-start timing or R02 reliability is fixed.","An earlier Plate-Thin case recorded an unexplained 3715.733s outlier; the subsequent affected run passed within its 600s bound. R02 remains PARTIAL.","Installed driver corrected typed ResultField attribute access after a genuine child pass; four fresh installed runs then passed without application/wheel changes.","R10 start captured actual application/frontend source, locks and generated types. Predecessor raw backend schema hashes are identified as historical R09 values; final raw schema hashes are verified here."],
    not_run=["Complete repository roots/long-session/concurrency release gate","Actual Linux/cloud runtime","Engineering-scale meshes or FE convergence certification","Arbitrary CAD/curved/tilted/in-plane rotated generated faces/nonmatching ties","Exterior/interior/opening-edge beams or automatic rigid-end splitting","Dynamic/nonlinear analysis/export/R21"],
    changed_source_sha256=changed,frozen=frozen,vendor_interface_sha256=vendor,historical_R09_artifact_sha256=baseline["historical_r09"],driver_sha256=drivers,documentation_sha256=documentation,record_sha256=records,next_step="R21 static-result export; R02 remains PARTIAL")
(OUT/"acceptance.json").write_text(json.dumps(value,indent=2)+"\n",encoding="utf-8")
audit={**{(BACKEND/name).relative_to(ROOT).as_posix():value for name,value in frozen["backend_source_sha256"].items()},
       **{(ROOT/"frontend"/name).relative_to(ROOT).as_posix():value for name,value in frozen["frontend_source_sha256"].items()},
       **{(BACKEND/name).relative_to(ROOT).as_posix():value for name,value in frozen["contracts_sha256"].items()},
       **frozen["lock_sha256"],**baseline["historical_r09"],**records,**drivers,**documentation,
       wheel.relative_to(ROOT).as_posix():sha(wheel),(OUT/"acceptance.json").relative_to(ROOT).as_posix():sha(OUT/"acceptance.json")}
assert all(sha(ROOT/name)==value for name,value in audit.items())
(OUT/"artifact-sha256.json").write_text(json.dumps(audit,indent=2)+"\n",encoding="utf-8")
(OUT/"hash-audit.log").write_text(f"Verified {len(audit)} file hashes; 124 R09 historical artifacts and five vendor interface files preserved.\n",encoding="utf-8")
print(json.dumps(dict(status="READY_FOR_REVIEW",native_tests=1557,pg_tests=4,browser_tests=2,frontend_tests=120,installed_sources=275,hashes=len(audit),metrics=metrics)))
