from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text, update

from fea_backend.application.security.service import AuthorizationService
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.infrastructure.db.mappings import MembershipRow
from fea_backend.infrastructure.db.uow import PostgresUnitOfWork
from fea_backend.infrastructure.identity.admin import IdentityAdministrator
from fea_backend.infrastructure.identity.store import PostgresIdentityStore

pytestmark = pytest.mark.postgres


def test_identity_context_is_removed_on_single_connection_reuse(
    admin_engine,
    app_url,
    scopes,
    make_graph,
):
    make_graph(scopes[0])
    issued = IdentityAdministrator(admin_engine).issue_service(scopes[0], frozenset({"model:read"}))
    engine = make_engine(app_url, pool_size=1, max_overflow=0)
    try:
        store = PostgresIdentityStore(engine)
        actor = store.authenticate_opaque(issued.token, allow_local=False)
        _, scope = AuthorizationService(store).require(actor, scopes[0].project_id, "model:read")
        with PostgresUnitOfWork(engine, scope) as uow:
            uow.projects.get()
            uow.commit()
        with engine.connect() as conn:
            for key in [
                "tenant_id",
                "principal_id",
                "project_id",
                "credential_id",
                "binding_id",
                "identity_expires_at",
            ]:
                assert (
                    conn.scalar(text(f"SELECT nullif(current_setting('fea.{key}',true),'')"))
                    is None
                )
            assert conn.scalar(text("SELECT count(*) FROM fea.projects")) == 0
    finally:
        engine.dispose()


def test_expired_captured_scope_is_rejected_by_rls(admin_engine, app_engine, scopes, make_graph):
    make_graph(scopes[0])
    expired = scopes[0].model_copy(
        update={"identity_expires_at": datetime.now(UTC) - timedelta(seconds=1)}
    )
    with pytest.raises(BackendError) as failure:
        with PostgresUnitOfWork(app_engine, expired) as uow:
            uow.projects.get()
    assert failure.value.code == "RESOURCE_NOT_FOUND"


def test_tenant_membership_revocation_prevents_reconnect_or_download(
    admin_engine,
    app_engine,
    scopes,
    make_graph,
):
    make_graph(scopes[0])
    issued = IdentityAdministrator(admin_engine).issue_service(
        scopes[0], frozenset({"model:read", "results:read"})
    )
    store = PostgresIdentityStore(app_engine)
    actor = store.authenticate_opaque(issued.token, allow_local=False)
    auth = AuthorizationService(store)
    auth.require(actor, scopes[0].project_id, "results:read")
    with admin_engine.begin() as conn:
        conn.execute(
            update(MembershipRow)
            .where(MembershipRow.user_id == actor.principal_id)
            .values(active=False)
        )
    with pytest.raises(BackendError) as failure:
        auth.revalidate(actor, scopes[0].project_id, "results:read")
    assert failure.value.code == "RESOURCE_NOT_FOUND"
