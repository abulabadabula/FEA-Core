"""Operator-only local bootstrap/rotate/revoke. Never prints a bearer credential."""

import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.infrastructure.identity.admin import IdentityAdministrator, write_credential_file


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["bootstrap", "rotate", "revoke"])
    parser.add_argument("--credential-id", type=UUID)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    url = os.environ.get("FEA_IDENTITY_ADMIN_DATABASE_URL")
    if not url or urlsplit(url).hostname not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("Explicit local FEA_IDENTITY_ADMIN_DATABASE_URL required")
    if args.action != "revoke" and (args.output is None or args.output.exists()):
        parser.error("--output must name a new credential file")
    if args.action != "bootstrap" and args.credential_id is None:
        parser.error("--credential-id required")
    engine = make_engine(url)
    created = False
    try:
        admin = IdentityAdministrator(engine)

        def deliver(issued):
            nonlocal created
            write_credential_file(args.output, issued)
            created = True

        if args.action == "bootstrap":
            issued = admin.bootstrap_local(deliver=deliver)
        elif args.action == "rotate":
            issued = admin.rotate_local(args.credential_id, deliver=deliver)
        else:
            admin.revoke(args.credential_id)
            print(json.dumps({"status": "revoked"}))
            return 0
        print(
            json.dumps(
                {
                    "status": "issued",
                    "credential_id": str(issued.credential_id),
                    "credential_file": str(args.output),
                }
            )
        )
        return 0
    except Exception as exc:
        if created:
            args.output.unlink(missing_ok=True)
        print(
            json.dumps(
                {
                    "code": exc.code
                    if isinstance(exc, BackendError)
                    else "IDENTITY_PROVISIONING_FAILED"
                }
            )
        )
        return 2
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
