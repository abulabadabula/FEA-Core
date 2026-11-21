"""Real DB lease/readiness fault injection; numerical capability is accepted separately."""

import pytest
from sqlalchemy import text

from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.factory import artifact_store
from fea_backend.runtime.services import ServiceLease
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_http_jobs import registry as registry

pytestmark = pytest.mark.postgres


def test_actual_ready_requires_matching_fresh_service_storage_and_engine_evidence(
    http, queue_engine, admin_engine, registry
):
    client, _, _, app = http
    store_id = artifact_store(app.state.settings).store_id
    endpoint = "/api/v1/health/ready"
    assert client.get(endpoint).status_code == 503
    with ServiceLease(queue_engine, "worker", store_id, registry) as worker:
        with ServiceLease(queue_engine, "scheduler", store_id, registry):
            value = client.get(endpoint)
            assert value.status_code == 200 and value.json()["mode"] == "analysis"
            worker.stop.set()
            worker.thread.join(timeout=5)
            with admin_engine.begin() as conn:
                conn.execute(
                    text("""
                    UPDATE fea.runtime_services SET heartbeat_at=clock_timestamp()-interval '60s',
                        expires_at=clock_timestamp()-interval '1s' WHERE id=:id
                """),
                    {"id": worker.id},
                )
            assert client.get(endpoint).json()["checks"]["worker"] == "unavailable"
            worker.renew()
            assert client.get(endpoint).status_code == 200
            with admin_engine.begin() as conn:
                conn.execute(
                    text("UPDATE fea.runtime_services SET registry_hash=:hash WHERE id=:id"),
                    {"hash": "sha256:" + "0" * 64, "id": worker.id},
                )
            assert client.get(endpoint).status_code == 503
            with admin_engine.begin() as conn:
                conn.execute(
                    text("UPDATE fea.runtime_services SET registry_hash=:hash WHERE id=:id"),
                    {"hash": worker.fingerprint, "id": worker.id},
                )
            worker.renew()
            assert client.get(endpoint).status_code == 200
            with admin_engine.begin() as conn:
                conn.execute(
                    text(
                        "UPDATE fea.runtime_services SET store_id='TEST_ONLY_OTHER_STORE' "
                        "WHERE id=:id"
                    ),
                    {"id": worker.id},
                )
            assert client.get(endpoint).status_code == 503
    assert client.get(endpoint).status_code == 503


def test_application_role_cannot_advertise_a_worker(app_engine, registry):
    lease = ServiceLease(app_engine, "worker", "TEST_ONLY", registry)
    with pytest.raises(BackendError) as denied:
        lease.renew()
    assert denied.value.code == "QUEUE_WORKER_ROLE_REQUIRED"
