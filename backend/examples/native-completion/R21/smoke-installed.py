"""Run with the noneditable interpreter: actual bounded formatter on actual SDK rows."""
import csv
import hashlib
import io
import json
import sys
import tempfile
from pathlib import Path

import fea_backend
from fea_backend.domain.exports import StaticExchange
from fea_backend.domain.contracts import ResultField
from fea_backend.domain.execution import ProcessLimits
from fea_backend.native_policy import imported_vendor_modules
from fea_backend.workers.monitor.process import run_process

backend = Path(__file__).resolve().parents[3]
out = Path(__file__).parent
installed = Path(fea_backend.__file__).resolve().parent
assert installed != (backend / "src/fea_backend").resolve()
sources = sorted((backend / "src/fea_backend").rglob("*.py"))
assert all(p.read_bytes() == (installed / p.relative_to(backend / "src/fea_backend")).read_bytes() for p in sources)
input_path = max(out.glob("member_force-*.json"), key=lambda p: p.stat().st_mtime_ns)
original = StaticExchange.model_validate_json(input_path.read_bytes())
assert len(original.rows) == 704
attempts = out / "installed-attempts"
attempts.mkdir(exist_ok=True)
receipts = []
for format in ("csv", "json"):
    private = Path(tempfile.mkdtemp(prefix=format + "-", dir=attempts)).resolve()
    assert private.is_relative_to(attempts.resolve())
    (private / "metadata.json").write_text(original.metadata.model_dump_json(), encoding="utf-8")
    with (private / "rows.jsonl").open("w", encoding="utf-8", newline="\n") as stream:
        for row in original.rows:
            stream.write(row.model_dump_json() + "\n")
    directory = private / "output"
    directory.mkdir()
    measurements = run_process((sys.executable, "-I", "-m", "fea_backend.workers.export_child", format),
                               directory, ProcessLimits(wall_seconds=30, cpu_seconds=30,
                               memory_mib=256, output_bytes=16_777_216 + 4096))
    (private / "measurements.json").write_text(measurements.model_dump_json(), encoding="utf-8")
    assert measurements.error_code is None, measurements
    assert json.loads((directory / "outcome.json").read_text())["rows"] == 704
    data = (directory / ("export." + format)).read_bytes()
    if format == "json":
        assert StaticExchange.model_validate_json(data) == original
    else:
        records = list(csv.DictReader(io.StringIO(data.decode(), newline="")))
        chunks = [json.loads(r["metadata_json"]) for r in records if r["record_type"] == "metadata"]
        metadata = json.loads("".join(c["text"] for c in chunks))
        rows = [{k:json.loads(r[k]) for k in ResultField.model_fields} for r in records if r["record_type"] == "field"]
        assert StaticExchange.model_validate(dict(metadata=metadata, rows=rows, row_count=len(rows))) == original
    receipts.append(dict(format=format, rows=704, checksum="sha256:" + hashlib.sha256(data).hexdigest(),
                         measurements=measurements.model_dump(mode="json")))
assert not imported_vendor_modules(), imported_vendor_modules()
print(json.dumps(dict(status="passed", installed_sources=len(sources), source_bytes_equal=True,
    input=str(input_path), input_sha256=hashlib.sha256(input_path.read_bytes()).hexdigest(),
    vendor_modules_imported=list(imported_vendor_modules()), exports=receipts), indent=2))
