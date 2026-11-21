"""Installed-runtime harness: production Worker factory, no replacement solver or queue."""

import argparse
import io
import json
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--expected-source", required=True)
    parser.add_argument("--ticks", type=int, choices=(1, 2), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    import fea_backend
    from fea_backend.native_policy import imported_vendor_modules, install

    install()
    from alembic.script import ScriptDirectory

    from fea_backend.config import Settings
    from fea_backend.infrastructure.db.migrate import migration_config
    from fea_backend.solvers.native.advanced3d.common import source_hash
    from fea_backend.workers.__main__ import run

    package = Path(fea_backend.__file__).resolve().parent
    assert "site-packages" in package.parts, "A noneditable runtime is required"
    assert source_hash() == args.expected_source, "Installed source differs"
    migrations = ScriptDirectory.from_config(migration_config())
    assert Path(migrations.dir).resolve().is_relative_to(package / "_migrations")
    head = migrations.get_current_head()
    from fea_backend.infrastructure.backup.common import HEAD

    assert head == HEAD
    import runpy

    workspace = Path(__file__).resolve().parents[2]
    runtime_root = Path(sys.prefix).resolve().parent
    helpers = runpy.run_path(str(Path(__file__).with_name("qualify_history_installed.py")))
    audited = helpers["audit"](
        workspace, runtime_root / "wheels/fea_backend-0.1.0-py3-none-any.whl", args.expected_source
    )
    settings = Settings(_env_file=None)
    records = []
    for _ in range(args.ticks):
        started = time.monotonic()
        output = io.StringIO()
        with redirect_stdout(output):
            run(settings, once=True)
        value = json.loads(output.getvalue())
        assert value["status"] == "processed", value
        records.append({**value, "elapsed_seconds": time.monotonic() - started})
    assert not imported_vendor_modules()
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(
            {
                "status": "passed",
                "package": str(package),
                "python": sys.executable,
                "runtime_source_hash": source_hash(),
                "migration_head": head,
                "audit": audited,
                "migration_directory": migrations.dir,
                "worker_factory": "fea_backend.workers.__main__.run(once=True)",
                "records": records,
                "vendor_modules_imported": imported_vendor_modules(),
            },
            stream,
            indent=2,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
