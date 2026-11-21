import pytest

from fea_backend.errors import BackendError
from fea_backend.infrastructure.identity.store import PostgresIdentityStore


def test_malformed_opaque_credential_is_rejected_before_database_access():
    class NoDatabaseFixture:
        def begin(self):
            raise AssertionError("Malformed credential attempted database access")

    with pytest.raises(BackendError) as failure:
        PostgresIdentityStore(NoDatabaseFixture()).authenticate_opaque(
            "fea_invalid", allow_local=True
        )
    assert failure.value.code == "AUTH_INVALID"
