"""Run with the isolated installed interpreter; compare package and wheel bytes."""
import hashlib
import importlib.metadata as metadata
import json
import sys
import zipfile
from pathlib import Path

import fea_backend
from alembic.script import ScriptDirectory
from fea_backend.infrastructure.db.migrate import migration_config
from fea_backend.native_policy import imported_vendor_modules

backend = Path(__file__).resolve().parents[3]
out = Path(__file__).parent
package = Path(fea_backend.__file__).resolve().parent
assert package != (backend / "src/fea_backend").resolve()
assert sys.flags.isolated
wheel = backend / ".tools/native-completion-r24/fea_backend-0.1.0-py3-none-any.whl"

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

sources = {}
migrations = {}
with zipfile.ZipFile(wheel) as archive:
    for path in sorted((backend / "src/fea_backend").rglob("*.py")):
        relative = path.relative_to(backend / "src/fea_backend")
        assert path.read_bytes() == (package / relative).read_bytes()
        assert path.read_bytes() == archive.read("fea_backend/" + relative.as_posix())
        sources[path.relative_to(backend).as_posix()] = sha(path)
    for path in sorted((backend / "migrations").rglob("*.py")):
        relative = path.relative_to(backend / "migrations")
        assert path.read_bytes() == (package / "_migrations" / relative).read_bytes()
        assert path.read_bytes() == archive.read("fea_backend/_migrations/" + relative.as_posix())
        migrations[relative.as_posix()] = sha(path)
    assert not any(name.startswith("tests/") for name in archive.namelist())
head = ScriptDirectory.from_config(migration_config()).get_current_head()
assert head == "0012_result_exports"
distributions = {item.metadata["Name"].lower(): item.version for item in metadata.distributions()}
for excluded in ("pytest", "ruff", "mypy", "boto3", "botocore", "pynitefea", "pynite", "femaster"):
    assert excluded not in distributions, excluded
assert not imported_vendor_modules()
value = dict(status="passed", python=sys.executable, isolated=True,
             package_directory=str(package), source_sha256=sources,
             migrations_sha256=migrations, migration_head=head,
             wheel_sha256=sha(wheel), distributions=distributions,
             vendor_modules_imported=[], source_and_wheel_bytes_equal=True)
(out / "dependencies-installed.json").write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
print(json.dumps(dict(status="passed", sources=len(sources), migrations=len(migrations),
                     distributions=len(distributions), migration_head=head,
                     source_and_wheel_bytes_equal=True, vendor_modules_imported=[])))

