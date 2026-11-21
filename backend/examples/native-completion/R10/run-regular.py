"""Bounded affected native regression; run from backend using the development interpreter."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

root=Path(__file__).resolve().parents[3]
out=root/"examples/native-completion/R10"
targets=["tests/contracts","tests/security","tests/integration/artifacts","tests/preprocessing","tests/unit",
         "tests/numerical/frame2d","tests/numerical/plane2d","tests/numerical/shells","tests/numerical/meshing",
         "tests/numerical/native3d/test_native3d_pipeline.py",
         "tests/numerical/postprocessing/test_native_shared_static.py",
         "tests/numerical/postprocessing/test_native_combinations_quality.py"]
command=[sys.executable,"-m","pytest","-q",*targets,"--tb=short",
         "--junitxml=examples/native-completion/R10/regression-final.xml",
         "--native-report=examples/native-completion/R10/regression-final-native.json"]
start=time.monotonic()
timed_out=False
with (out/"regression-final.log").open("w",encoding="utf-8") as stream:
    process=subprocess.Popen(command,cwd=root,stdout=stream,stderr=subprocess.STDOUT,
                             creationflags=subprocess.CREATE_NO_WINDOW if os.name=="nt" else 0)
    try:
        code=process.wait(timeout=600)
    except subprocess.TimeoutExpired:
        timed_out=True
        if os.name=="nt" and process.poll() is None:
            subprocess.run(["taskkill","/PID",str(process.pid),"/T","/F"],capture_output=True,check=False)
        elif process.poll() is None:
            process.kill()
        process.wait(timeout=30)
        code=124
receipt=dict(command=command,targets=targets,timeout_seconds=600,timed_out=timed_out,exit_code=code,elapsed_seconds=time.monotonic()-start)
(out/"regression-runner.json").write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf-8")
print(json.dumps(receipt))
print("\n".join((out/"regression-final.log").read_text(encoding="utf-8").splitlines()[-32:]))
raise SystemExit(code)
