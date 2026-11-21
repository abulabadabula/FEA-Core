"""Bounded pure-CPython diagnostic A/B; no backend, database or numeric code."""
import faulthandler
import gc
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

out = Path(__file__).parent
if len(sys.argv) == 2:
    mode = sys.argv[1]
    stop = threading.Event()
    def inspect():
        while not stop.wait(0.005):
            # CPython retains frame references under the GIL, unlike the C watchdog.
            frames = sys._current_frames()
            for frame in frames.values():
                for _ in range(64):
                    if frame is None:
                        break
                    code, line, frame = frame.f_code, frame.f_lineno, frame.f_back
                    assert isinstance(code.co_name, str) and isinstance(line, int)
    if mode == "watchdog":
        faulthandler.dump_traceback_later(0.005, repeat=True)
    observer = threading.Thread(target=inspect) if mode == "gil_frames" else None
    if observer:
        observer.start()
    started, count = time.monotonic(), 0
    try:
        while time.monotonic() - started < 15:
            namespace = {}
            exec("def probe(n):\n if n: return probe(n-1)\n return sum(range(40))", namespace)
            assert namespace["probe"](20) == 780
            count += 1
            if count % 64 == 0:
                gc.collect()
    finally:
        faulthandler.cancel_dump_traceback_later()
        stop.set()
        if observer:
            observer.join(timeout=2)
    print(json.dumps(dict(mode=mode, iterations=count, python=sys.version)))
else:
    receipts = []
    for mode in ("watchdog", "gil_frames"):
        with (out / ("diagnostic-" + mode + ".log")).open("wb") as stream:
            started = time.monotonic()
            command = [sys.executable, "-I", str(Path(__file__).resolve()), mode]
            process = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, timeout=30,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        receipts.append(dict(mode=mode, exit_code=process.returncode,
                             elapsed_seconds=time.monotonic()-started,
                             timeout_seconds=30, command=command))
    (out / "diagnostic-ab.json").write_text(json.dumps(receipts, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(receipts))
