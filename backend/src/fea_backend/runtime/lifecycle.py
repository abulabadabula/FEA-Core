"""Operator lifecycle CLI. No secrets/SQL/tool stderr in command diagnostics."""

import json
import os
from argparse import Namespace
from pathlib import Path

from pydantic import ValidationError

from fea_backend.config import Settings
from fea_backend.errors import BackendError
from fea_backend.infrastructure.backup.common import local_url
from fea_backend.infrastructure.db.engine import make_engine


def dispatch(args: Namespace) -> int:
    try:
        if args.command == "inspect-backup":
            from fea_backend.infrastructure.backup.snapshot import inspect_backup

            value = inspect_backup(args.source)
            print(
                json.dumps(
                    dict(
                        status="verified",
                        objects=len(value.objects),
                        schema=value.schema_revision,
                        references=value.references.model_dump(mode="json")
                        if value.references
                        else None,
                    )
                )
            )
            return 0
        url = os.environ.get(args.operator_url_env)
        if not url:
            raise BackendError(
                "MAINTENANCE_OPERATOR_REQUIRED", "Explicit operator environment variable required"
            )
        parsed = local_url(url)
        if args.command == "restore":
            from fea_backend.infrastructure.backup.restore import restore

            value_out = restore(
                url, args.source, args.destination, args.credential_id, args.pg_bin, port=args.port
            )
        else:
            if args.env_file is not None and not Path(args.env_file).is_file():
                raise BackendError(
                    "CONFIG_ENV_FILE_INVALID", "Explicit runtime configuration file is missing"
                )
            settings = Settings(_env_file=args.env_file)
            if settings.profile != "local" or settings.artifact_backend != "local":
                raise BackendError("BACKUP_BACKEND_UNSUPPORTED", "Local profile/files required")
            if settings.database_url:
                configured = local_url(settings.database_url.get_secret_value())
                if (configured.host, configured.port or 5432, configured.database) != (
                    parsed.host,
                    parsed.port or 5432,
                    parsed.database,
                ):
                    raise BackendError(
                        "MAINTENANCE_DATABASE_MISMATCH", "Operator/config databases differ"
                    )
            engine = make_engine(url, pool_size=1, max_overflow=0)
            try:
                if args.command == "backup":
                    from fea_backend.infrastructure.backup.snapshot import backup

                    value_out = backup(engine, url, settings, args.destination, args.pg_bin)
                else:
                    from fea_backend.infrastructure.backup.gc import collect

                    value_out = collect(
                        engine,
                        settings.data_dir / "artifacts",
                        args.tenant_id,
                        args.project_id,
                        apply=args.apply,
                        older_hours=args.older_hours,
                        limit=args.limit,
                    )
            finally:
                engine.dispose()
        print(json.dumps(value_out))
        return 0
    except BackendError as exc:
        print(json.dumps(dict(code=exc.code)))
    except ValidationError:
        print(json.dumps(dict(code="MAINTENANCE_INPUT_INVALID")))
    except KeyboardInterrupt:
        return 130
    except Exception:
        print(json.dumps(dict(code="MAINTENANCE_OPERATION_FAILED")))
    return 2
