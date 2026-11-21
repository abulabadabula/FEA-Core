"""Run declared real PG/browser profiles serially, retaining each round separately."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

backend = Path(__file__).resolve().parents[3]
root = backend.parent
out = Path(__file__).parent
config = json.loads((out / "profiles-config.json").read_text())
frozen = json.loads((out / "frozen-inputs.json").read_text())
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def verify():
    for group, values in frozen.items():
        for name, expected in values.items():
            assert sha(root / name) == expected, (group, name)
    for name, expected in json.loads((out / "predecessor-audit.json").read_text()).items():
        assert sha(root / name) == expected, ("predecessor", name)

env = {**os.environ, "FEA_NATIVE_EVIDENCE_STEP":"R30", "OPENBLAS_NUM_THREADS":"1", "OMP_NUM_THREADS":"1",
       "FEA_TEST_RUNTIME_PYTHON":str(backend / ".venv-native/Scripts/python.exe"),
       "FEA_R21_WORKER_PYTHON":str(backend / ".venv-native/Scripts/python.exe"),
       "FEA_BROWSER_MODULE":"C:/Users/CSEen/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright",
       "FEA_BROWSER_EXECUTABLE":"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"}
env.pop("FEA_BROWSER_R08", None)
for name in ("FEA_R09_BROWSER_ROUND", "FEA_R10_BROWSER_ROUND", "FEA_R21_BROWSER_ROUND", "FEA_R22_BROWSER_ROUND"):
    env[name] = "1"
selected = sys.argv[1:] or list(config)
runs_path = out / "runs.json"
runs = json.loads(runs_path.read_text()) if runs_path.exists() else {}
runs["ordinary"] = dict(kind="ordinary", junit="backend/examples/native-completion/R30/ordinary-first.xml",
    native="backend/examples/native-completion/R30/ordinary-first-native.json",
    runner="backend/examples/native-completion/R30/ordinary-first-runner.json")
for label in selected:
    spec = config[label]
    verify()
    if label in runs:
        previous = json.loads((root / runs[label]["runner"]).read_text())
        assert previous["exit_code"] == 0 and previous["selected_test_paths"] == spec["targets"]
        print(json.dumps(dict(profile=label, status="already_passed_retained")), flush=True)
        continue
    destination = out / "profiles" / label
    destination.mkdir(parents=True, exist_ok=True)
    round_number = len(list(destination.glob("round-*.json")))+1
    log = destination / f"round-{round_number}.log"
    command = [sys.executable, "scripts/run_postgres_tests.py", "--timeout-seconds",str(spec["timeout_seconds"])]
    if spec["browser"]:
        command.append("--run-browser")
    for target in spec["targets"]:
        command.extend(["--test-path", target])
    print(json.dumps(dict(profile=label, status="starting", targets=spec["targets"])),flush=True)
    started = time.monotonic()
    with log.open("wb") as stream:
        process = subprocess.run(command, cwd=backend, env=env, stdout=stream, stderr=subprocess.STDOUT,
            timeout=spec["timeout_seconds"]+160, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    content = log.read_text(encoding="utf-8",errors="replace")
    identifiers = re.findall(r"run-[a-f0-9]{32}", content)
    assert identifiers, content[-2000:]
    source = backend / ".pg-test" / identifiers[-1]
    result = json.loads((source / "result.json").read_text())
    copy = destination / f"round-{round_number}"
    copy.mkdir()
    for name in ("pytest.xml", "pytest.log", "native-profile.json", "result.json"):
        if (source / name).exists(): shutil.copy2(source / name, copy / name)
    for relative in spec["receipts"]:
        receipt = out / relative
        for path in (receipt, receipt.with_suffix(".png")):
            if path.exists(): shutil.copy2(path, copy / path.name)
    value = dict(profile=label, command=command, exit_code=process.returncode,
                 elapsed_seconds=time.monotonic()-started, frozen_inputs_sha256=sha(out/"frozen-inputs.json"),
                 source_run=source.name, totals=result["test_totals"],
                 stopped=result["stopped_after_tests"], data_retained=result["database_data_retained"])
    (destination / f"round-{round_number}.json").write_text(json.dumps(value,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(value),flush=True)
    verify()
    if process.returncode:
        print(content[-7000:],flush=True)
        raise SystemExit(process.returncode)
    runs[label] = dict(kind="postgres", targets=spec["targets"],
                      junit=(copy/"pytest.xml").relative_to(root).as_posix(),
                      native=(copy/"native-profile.json").relative_to(root).as_posix(),
                      runner=(copy/"result.json").relative_to(root).as_posix())
    runs_path.write_text(json.dumps(runs,indent=2)+"\n",encoding="utf-8")
print(json.dumps(dict(status="selected_profiles_passed", profiles=len(runs)-1)),flush=True)
