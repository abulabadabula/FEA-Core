"""Audit the reused noneditable native package, without executing another solve."""

import hashlib
import importlib.metadata
import json
import zipfile
from pathlib import Path

import fea_backend
from fea_backend.native_policy import imported_vendor_modules
from fea_backend.solvers.native.advanced3d.common import source_hash

backend = Path(__file__).resolve().parents[4]
root = backend.parent
out = Path(__file__).parent
package = Path(fea_backend.__file__).resolve().parent
assert "site-packages" in package.parts and ".venv-native" in package.parts
wheel = root / ".tools/native-completion-r12-s3/fea_backend-0.1.0-py3-none-any.whl"
sources = {p.relative_to(backend / "src").as_posix(): p.read_bytes()
           for p in sorted((backend / "src/fea_backend").rglob("*.py"))}
with zipfile.ZipFile(wheel) as archive:
    packaged = {n: archive.read(n) for n in archive.namelist()
                if n.startswith("fea_backend/") and n.endswith(".py") and not n.startswith("fea_backend/_migrations/")}
assert sources == packaged
assert all((package.parent / name).read_bytes() == value for name, value in sources.items())
source_root = backend / "src/fea_backend"
development_hash = "sha256:" + hashlib.sha256(b"".join(
    p.relative_to(source_root).as_posix().encode() + b"\0" + p.read_bytes() + b"\0"
    for p in sorted(source_root.rglob("*.py"))
)).hexdigest()
assert source_hash() == development_hash
distributions = sorted((d.metadata["Name"], d.version) for d in importlib.metadata.distributions())
assert len(distributions) == 34
assert not any(any(x in name.casefold() for x in ("pynite", "femaster")) for name, _ in distributions)
assert not imported_vendor_modules()
target = out / "installed-audit-input-boundary.json"
assert not target.exists()
target.write_text(json.dumps(dict(
    status="passed", package=str(package), wheel=wheel.relative_to(root).as_posix(),
    wheel_sha256=hashlib.sha256(wheel.read_bytes()).hexdigest(), source_count=len(sources),
    sources={name: hashlib.sha256(value).hexdigest() for name, value in sources.items()},
    runtime_source_hash=development_hash, distributions=distributions, vendor_modules_imported=[],
), indent=2) + "\n", encoding="utf-8")
print(json.dumps(dict(status="passed", sources=len(sources), distributions=len(distributions), source_hash_equal=True)))
