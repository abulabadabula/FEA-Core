"""Bounded GIL-held frame snapshots; retain pytest's separate fatal fault handler.

CPython 3.12.10's native traceback watchdog can race with schema/frame teardown.
This Python thread retains frame references instead of walking live C frames.
No locals, source lines, arguments, absolute filenames or exception text are emitted.
"""

import os
import sys
import threading
from pathlib import Path


def snapshot(stream):
    frames = sys._current_frames()
    lines = ["FEA diagnostic snapshot (Python frames; no locals):"]
    for thread_id, frame in sorted(frames.items())[:64]:
        lines.append(f"Thread {thread_id}:")
        for _ in range(128):
            if frame is None:
                break
            code = frame.f_code
            lines.append(f"  {Path(code.co_filename).name}:{frame.f_lineno} in {code.co_name}")
            frame = frame.f_back
    # Drop the graph before file I/O can release the GIL.
    del frames, frame
    stream.write("\n".join(lines) + "\n")
    stream.flush()


def pytest_addoption(parser):
    parser.addoption("--safe-traceback-seconds", type=float, default=0)


def pytest_configure(config):
    interval = config.getoption("--safe-traceback-seconds")
    if not 0 <= interval <= 60:
        raise ValueError("Diagnostic interval must be between zero and 60 seconds")
    stop = threading.Event()
    failures = []
    stream = os.fdopen(os.dup(sys.__stderr__.fileno()), "w", encoding="utf-8") if interval else None

    def observe():
        while not stop.wait(interval):
            try:
                snapshot(stream)
            except Exception:
                failures.append(True)
                return

    thread = threading.Thread(target=observe, daemon=True) if interval else None
    config._fea_diagnostics = stop, thread, failures, stream
    if thread:
        thread.start()


def pytest_sessionfinish(session, exitstatus):
    stop, thread, failures, _ = session.config._fea_diagnostics
    stop.set()
    if thread:
        thread.join(timeout=2)
        if thread.is_alive() or failures:
            session.exitstatus = 1


def pytest_unconfigure(config):
    state = getattr(config, "_fea_diagnostics", None)
    if state:
        stop, thread, _, stream = state
        stop.set()
        if thread:
            thread.join(timeout=2)
        if stream:
            stream.close()
