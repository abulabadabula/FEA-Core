"""Explicit operator provisioning; this adapter is never attached to the API runtime."""

import csv
import json
import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import Engine, insert, select, update

from fea_backend.domain.contracts import ProjectScope
from fea_backend.domain.security import ACTIONS
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.mappings import (
    CredentialRow,
    IdentityBindingRow,
    MembershipRow,
    ProjectMembershipRow,
    ProjectRow,
    TenantRow,
    UserRow,
)
from fea_backend.infrastructure.identity.tokens import issue_token, token_digest


@dataclass(frozen=True)
class IssuedCredential:
    credential_id: UUID
    principal_id: UUID
    tenant_id: UUID
    expires_at: datetime
    token: str = field(repr=False)
    project_id: UUID | None = None


def restrict_private_path(path: Path) -> None:
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        output = subprocess.check_output(
            ["whoami", "/user", "/fo", "csv", "/nh"], text=True, creationflags=flags
        )
        sid = next(csv.reader([output.strip()]))[1]
        if not sid.startswith("S-1-"):
            raise BackendError("CREDENTIAL_FILE_FAILED", "Cannot identify local account")
        subprocess.run(
            [
                "icacls",
                str(path),
                "/inheritance:r",
                "/grant:r",
                f"*{sid}:" + ("(OI)(CI)(F)" if path.is_dir() else "(F)"),
            ],
            check=True,
            capture_output=True,
            creationflags=flags,
        )
    else:
        path.chmod(0o700 if path.is_dir() else 0o600)


def write_private_file(path: Path, content: str) -> None:
    """Exclusive file with permissions restricted before writing any secret."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        restrict_private_path(path)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            descriptor = -1
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        if descriptor >= 0:
            os.close(descriptor)
        path.unlink(missing_ok=True)
        raise


def write_credential_file(path: Path, issued: IssuedCredential) -> None:
    payload = {
        "token": issued.token,
        "credential_id": str(issued.credential_id),
        "principal_id": str(issued.principal_id),
        "tenant_id": str(issued.tenant_id),
        "project_id": str(issued.project_id) if issued.project_id else None,
        "expires_at": issued.expires_at.isoformat(),
    }
    write_private_file(path, json.dumps(payload))


class IdentityAdministrator:
    def __init__(self, operator_engine: Engine) -> None:
        self.engine = operator_engine

    def bootstrap_local(
        self, *, deliver: Callable[[IssuedCredential], None] | None = None
    ) -> IssuedCredential:
        user, tenant, credential = uuid4(), uuid4(), uuid4()
        token = issue_token()
        expires = datetime.now(UTC) + timedelta(days=30)
        with self.engine.begin() as conn:
            existing = conn.scalar(
                select(IdentityBindingRow.id).where(
                    IdentityBindingRow.issuer == "local://single-user",
                    IdentityBindingRow.subject == "owner",
                )
            )
            if existing:
                raise BackendError(
                    "LOCAL_IDENTITY_EXISTS", "Local identity already exists; rotate it"
                )
            conn.execute(insert(UserRow).values(id=user, external_subject="local:" + str(user)))
            conn.execute(insert(TenantRow).values(id=tenant, name="Local workspace"))
            conn.execute(insert(MembershipRow).values(tenant_id=tenant, user_id=user, role="owner"))
            conn.execute(
                insert(IdentityBindingRow).values(
                    id=uuid4(), user_id=user, issuer="local://single-user", subject="owner"
                )
            )
            conn.execute(
                insert(CredentialRow).values(
                    id=credential,
                    user_id=user,
                    tenant_id=tenant,
                    kind="local",
                    token_hash=token_digest(token),
                    scopes=sorted(ACTIONS),
                    expires_at=expires,
                )
            )
            issued = IssuedCredential(credential, user, tenant, expires, token)
            if deliver:
                deliver(issued)
        return issued

    def rotate_local(
        self, credential_id: UUID, *, deliver: Callable[[IssuedCredential], None] | None = None
    ) -> IssuedCredential:
        with self.engine.begin() as conn:
            row = (
                conn.execute(
                    select(CredentialRow)
                    .where(
                        CredentialRow.id == credential_id,
                        CredentialRow.kind == "local",
                        CredentialRow.revoked_at.is_(None),
                    )
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise BackendError("RESOURCE_NOT_FOUND", "Local credential unavailable")
            token, new_id = issue_token(), uuid4()
            expires = datetime.now(UTC) + timedelta(days=30)
            conn.execute(
                update(CredentialRow)
                .where(CredentialRow.id == credential_id, CredentialRow.revoked_at.is_(None))
                .values(revoked_at=datetime.now(UTC))
            )
            conn.execute(
                insert(CredentialRow).values(
                    id=new_id,
                    user_id=row["user_id"],
                    tenant_id=row["tenant_id"],
                    kind="local",
                    token_hash=token_digest(token),
                    scopes=sorted(ACTIONS),
                    expires_at=expires,
                )
            )
            issued = IssuedCredential(new_id, row["user_id"], row["tenant_id"], expires, token)
            if deliver:
                deliver(issued)
        return issued

    def revoke(self, credential_id: UUID) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                update(CredentialRow)
                .where(CredentialRow.id == credential_id, CredentialRow.revoked_at.is_(None))
                .values(revoked_at=datetime.now(UTC))
            )

    def bind_oidc(self, principal_id: UUID, issuer: str, subject: str) -> UUID:
        binding = uuid4()
        with self.engine.begin() as conn:
            conn.execute(
                insert(IdentityBindingRow).values(
                    id=binding, user_id=principal_id, issuer=issuer, subject=subject
                )
            )
        return binding

    def issue_service(
        self,
        operator_scope: ProjectScope,
        scopes: frozenset[str],
        *,
        lifetime: timedelta = timedelta(days=1),
    ) -> IssuedCredential:
        if (
            not scopes
            or not scopes <= ACTIONS - {"project:manage", "analysis:cancel:any"}
            or not timedelta(0) < lifetime <= timedelta(days=90)
        ):
            raise BackendError("SERVICE_SCOPE_INVALID", "Bounded service scope and expiry required")
        with self.engine.begin() as conn:
            # Operator connection is intentionally separate from the application pool.
            project = (
                conn.execute(
                    select(ProjectRow).where(
                        ProjectRow.id == operator_scope.project_id,
                        ProjectRow.tenant_id == operator_scope.tenant_id,
                        ProjectRow.deleted_at.is_(None),
                    )
                )
                .mappings()
                .one_or_none()
            )
            role = conn.scalar(
                select(MembershipRow.role)
                .where(
                    MembershipRow.tenant_id == operator_scope.tenant_id,
                    MembershipRow.user_id == operator_scope.principal_id,
                    MembershipRow.active,
                )
                .with_for_update()
            )
            if project is None or role not in {"owner", "admin"}:
                raise BackendError(
                    "ACTION_FORBIDDEN", "Only an active tenant administrator may grant"
                )
            user, credential, token = uuid4(), uuid4(), issue_token()
            expires = datetime.now(UTC) + lifetime
            conn.execute(insert(UserRow).values(id=user, external_subject="service:" + str(user)))
            conn.execute(
                insert(MembershipRow).values(
                    tenant_id=operator_scope.tenant_id, user_id=user, role="editor"
                )
            )
            conn.execute(
                insert(ProjectMembershipRow).values(
                    tenant_id=operator_scope.tenant_id,
                    project_id=operator_scope.project_id,
                    user_id=user,
                    role="editor",
                )
            )
            conn.execute(
                insert(CredentialRow).values(
                    id=credential,
                    user_id=user,
                    tenant_id=operator_scope.tenant_id,
                    project_id=operator_scope.project_id,
                    kind="service",
                    token_hash=token_digest(token),
                    scopes=sorted(scopes),
                    expires_at=expires,
                )
            )
        return IssuedCredential(
            credential, user, operator_scope.tenant_id, expires, token, operator_scope.project_id
        )
