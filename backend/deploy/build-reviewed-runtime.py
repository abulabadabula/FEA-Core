"""LOCAL ONLY: rebuild the existing wheel from qualified sources without dependency changes."""

import argparse
import base64
import csv
import hashlib
import io
import json
import os
import zipfile
from pathlib import Path

if os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"):
    raise SystemExit("Runtime qualification/packaging is local only")
parser = argparse.ArgumentParser()
parser.add_argument("--package-only", action="store_true", help="Build locally without changing SQL release guards")
parser.add_argument(
    "--deployment-prefix", choices=("cloud-modal", "cloud-planar-modal"), default="cloud-modal"
)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
runtime = root / "runtime"
release_path = runtime / "release.json"
release = json.loads(release_path.read_text(encoding="utf-8"))
wheel = runtime / release["wheel"]
old_bytes = wheel.read_bytes()
assert hashlib.sha256(old_bytes).hexdigest() == release["sha256"]
backup = root.parent / ".operations/modal-runtime-backup"
backup.mkdir(exist_ok=True)
if not (backup / wheel.name).exists():
    (backup / wheel.name).write_bytes(old_bytes)
    (backup / "release.json").write_bytes(release_path.read_bytes())
previous_backup = root.parent / ".operations/runtime-backups" / release["sha256"]
previous_backup.mkdir(parents=True, exist_ok=True)
if not (previous_backup / wheel.name).exists():
    (previous_backup / wheel.name).write_bytes(old_bytes)
    (previous_backup / "release.json").write_bytes(release_path.read_bytes())
source = root / "src/fea_backend"
receipt = json.loads((source / "solvers/native/cloud_receipt.json").read_text(encoding="utf-8"))
assert receipt["generated_locally"] and receipt["modal"]
for name, sha in receipt["source_hashes"].items():
    data = (source / name).read_text(encoding="utf-8").encode()
    assert "sha256:" + hashlib.sha256(data).hexdigest() == sha, name
with zipfile.ZipFile(io.BytesIO(old_bytes)) as archive:
    files = {
        name: archive.read(name) for name in archive.namelist() if not name.endswith("/RECORD")
    }
for path in source.rglob("*"):
    if path.is_file() and path.suffix in {".py", ".json"} and "__pycache__" not in path.parts:
        files["fea_backend/" + path.relative_to(source).as_posix()] = path.read_bytes()
for path in (root / "migrations").rglob("*.py"):
    files["fea_backend/_migrations/" + path.relative_to(root / "migrations").as_posix()] = path.read_bytes()
files["fea_backend/_migrations/alembic.ini"] = (root / "alembic.ini").read_bytes()
record_name = "fea_backend-0.1.0.dist-info/RECORD"
record = io.StringIO(newline="")
writer = csv.writer(record)
for name, data in sorted(files.items()):
    sha = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
    writer.writerow((name, "sha256=" + sha, len(data)))
writer.writerow((record_name, "", ""))
files[record_name] = record.getvalue().encode()
output = io.BytesIO()
with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
    for name, data in sorted(files.items()):
        info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(info, data)
data = output.getvalue()
assert len(data) <= 2097152
wheel.write_bytes(data)
previous_sha = release["sha256"]
release["sha256"] = hashlib.sha256(data).hexdigest()
release_path.write_text(json.dumps(release, indent=2) + "\n", encoding="utf-8")
for suffix in (() if args.package_only else (".sql", "-runtime.sql", "-rollback.sql", "-resume.sql")):
    name = args.deployment_prefix + suffix
    path = root / "deploy" / name
    sql = path.read_text(encoding="utf-8").replace("MODAL_RUNTIME_SHA256", release["sha256"])
    baseline = (
        "2c1595cacebe19abdfa1826de68556570b935a8e164a8a68e95c923ec4e48a6e"
        if args.deployment_prefix == "cloud-planar-modal"
        else "6a636dd7f2171aff4e52d9853ead5c623fae5654ad1dc5bff90bb6530743cf19"
    )
    if previous_sha != baseline:
        sql = sql.replace(previous_sha, release["sha256"])
    path.write_text(sql, encoding="utf-8")
print(
    json.dumps(
        {
            "wheel_bytes": len(data),
            "sha256": release["sha256"],
            "snapshot_id": release["snapshot_id"],
        }
    )
)
