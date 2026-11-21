"""Actual API/schema churn A/B; no PostgreSQL, Worker or numerical solve involved."""
import faulthandler
import gc
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

out = Path(__file__).parent
if len(sys.argv) == 2:
    from fea_backend.api.app import create_app
    from fea_backend.config import Settings
    from fea_backend.native_policy import imported_vendor_modules
    mode, stop = sys.argv[1], threading.Event()
    def inspect():
        while not stop.wait(0.0005):
            frames = sys._current_frames()
            for frame in frames.values():
                for _ in range(128):
                    if frame is None:
                        break
                    code, line, frame = frame.f_code, frame.f_lineno, frame.f_back
                    assert isinstance(code.co_name, str) and isinstance(line, int)
    observer = threading.Thread(target=inspect) if mode == "gil_frames" else None
    faulthandler.enable()
    with open(os.devnull, "w") as timer_output:
        if mode == "watchdog":
            faulthandler.dump_traceback_later(0.0005, repeat=True, file=timer_output)
        if observer:
            observer.start()
        started, count = time.monotonic(), 0
        try:
            while time.monotonic()-started < 20:
                app = create_app(Settings(solver_allowlist=()))
                assert app.openapi()["paths"]
                del app
                gc.collect()
                count += 1
        finally:
            faulthandler.cancel_dump_traceback_later()
            stop.set()
            if observer:
                observer.join(timeout=2)
    assert not imported_vendor_modules()
    print(json.dumps(dict(mode=mode, apps=count, python=sys.version, vendor_modules_imported=[])))
else:
    receipts = []
    for mode in ("watchdog", "gil_frames"):
        command=[sys.executable,"-I",str(Path(__file__).resolve()),mode]
        with (out / ("schema-diagnostic-"+mode+".log")).open("wb") as stream:
            started=time.monotonic()
            process=subprocess.run(command,stdout=stream,stderr=subprocess.STDOUT,timeout=45,
                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        receipts.append(dict(mode=mode,exit_code=process.returncode,
            elapsed_seconds=time.monotonic()-started,timeout_seconds=45,command=command,
            timer_seconds=0.0005,scope="API/schema churn only, no database or numerical solve"))
    (out/"schema-diagnostic-ab.json").write_text(json.dumps(receipts,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(receipts))
