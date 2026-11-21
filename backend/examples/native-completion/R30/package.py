"""Package reviewed wheel/static assets without environments, credentials or databases."""
import hashlib
import json
import shutil
import zipfile
from pathlib import Path

backend = Path(__file__).resolve().parents[3]
root = backend.parent
out = Path(__file__).parent
destination = backend / ".tools/native-completion-r30"
destination.mkdir(exist_ok=True)
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
original = backend / ".tools/native-completion-r24/fea_backend-0.1.0-py3-none-any.whl"
wheel = destination / original.name
assert not wheel.exists()
shutil.copy2(original, wheel)
assert sha(wheel) == sha(original)
frontend = destination / "frontend-local.zip"
assert not frontend.exists()
dist = root / "frontend/dist"
with zipfile.ZipFile(frontend, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
    for path in sorted(dist.rglob("*")):
        if path.is_file():
            info = zipfile.ZipInfo(path.relative_to(dist).as_posix(), (1980,1,1,0,0,0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, path.read_bytes())
with zipfile.ZipFile(frontend) as archive:
    expected = {path.relative_to(dist).as_posix():sha(path) for path in dist.rglob("*") if path.is_file()}
    actual = {name:hashlib.sha256(archive.read(name)).hexdigest() for name in archive.namelist()}
    assert actual == expected and len(actual) == 9
value = dict(version="fea-local-delivery/1", milestone="S1-Windows-local-static",
    review_status="PENDING_CURRENT_INTEGRATION_CHECKS", full_g1_release_allowed=False,
    wheel=dict(path=wheel.relative_to(root).as_posix(),sha256=sha(wheel)),
    frontend=dict(path=frontend.relative_to(root).as_posix(),sha256=sha(frontend),files=actual),
    profile_sha256=sha(out/"profile.json"),inputs_sha256=sha(out/"frozen-inputs.json"),
    configuration="public relative API origin; runtime secrets provisioned separately",
    included="existing wheel and built static files only; no venv, database, bearer or operator environment")
(out/"delivery.json").write_text(json.dumps(value,indent=2)+"\n",encoding="utf-8")
print(json.dumps(dict(wheel_sha256=sha(wheel),frontend_sha256=sha(frontend),frontend_files=len(actual))))
