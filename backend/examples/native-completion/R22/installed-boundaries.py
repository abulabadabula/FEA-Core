"""Actual installed CLI rejects invalid bind ports/targets before writing an install."""
import contextlib
import io
import json
import os
import sys
from pathlib import Path
from uuid import uuid4

from fea_backend.cli import main
from fea_backend.native_policy import imported_vendor_modules
from fea_backend.runtime.control import _watch_stop
from fea_backend.errors import BackendError
from threading import Event

out = Path(__file__).parent
directory = out / ("boundary-" + uuid4().hex)
directory.mkdir()
assert sys.flags.isolated
os.environ["FEA_INIT_DATABASE_URL"] = "postgresql://unused@127.0.0.1/unused"
receipts = []
for port in (0, 65536):
    target = directory / ("invalid-port-" + str(port))
    stream = io.StringIO()
    with contextlib.redirect_stdout(stream):
        code = main(["init", "--directory", str(target), "--port", str(port)])
    value = json.loads(stream.getvalue())
    assert code == 2 and value["code"] == "CONFIG_INVALID" and not target.exists()
    receipts.append(dict(case="bind_port", port=port, exit_code=code, code=value["code"],
                         install_directory_created=False))
target = directory / "remote"
os.environ["FEA_INIT_DATABASE_URL"] = "postgresql://unused@remote.invalid/unused"
stream = io.StringIO()
with contextlib.redirect_stdout(stream):
    code = main(["init", "--directory", str(target)])
assert code == 2 and json.loads(stream.getvalue())["code"] == "INIT_LOCAL_DATABASE_REQUIRED"
assert not target.exists()
receipts.append(dict(case="remote_init_database", code="INIT_LOCAL_DATABASE_REQUIRED"))
marker = directory / "old.stop"
marker.write_text("retain operator marker", encoding="utf-8")
for path, expected in ((marker, "STOP_FILE_EXISTS"),
                       (directory / "missing/worker.stop", "STOP_FILE_INVALID")):
    try:
        _watch_stop(path, Event())
    except BackendError as exc:
        assert exc.code == expected
        receipts.append(dict(case="stop_path", code=exc.code))
    else:
        raise AssertionError("Unsafe stop marker accepted")
assert marker.read_text() == "retain operator marker"
assert not imported_vendor_modules()
value = dict(status="passed", runtime_python=sys.executable, cases=receipts,
             vendor_modules_imported=[], no_database_connection_or_install_write=True)
(out / "installed-boundaries.json").write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
print(json.dumps(value))
