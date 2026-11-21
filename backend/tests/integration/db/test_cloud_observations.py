"""Read-only cloud readiness, bounded operator evidence, and worker-only heartbeat."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.integration.db.test_cloud_outbox import cloud_schema as cloud_schema

pytestmark = pytest.mark.postgres


def test_evidence_expires_and_only_worker_can_record_heartbeat(
    cloud_schema, app_engine, queue_engine, admin_engine
):
    with app_engine.begin() as connection:
        assert connection.scalar(text("SELECT fea.cloud_readiness()")) == {
            "accepting": False,
            "queue": False,
            "scheduler": False,
        }
    with app_engine.begin() as connection, pytest.raises(DBAPIError):
        connection.execute(text("SELECT fea.cloud_note_compensation()"))
    with app_engine.begin() as connection, pytest.raises(DBAPIError):
        connection.execute(text("SELECT * FROM fea.cloud_observations"))
    with queue_engine.begin() as connection:
        connection.execute(text("SELECT fea.cloud_note_compensation()"))
    with admin_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE fea.cloud_observations SET "
                "queue_protocol='fea-core-native-worker-v1/1',queue_verified_at=clock_timestamp()"
            )
        )
    with app_engine.begin() as connection:
        assert connection.scalar(text("SELECT fea.cloud_readiness()")) == {
            "accepting": False,
            "queue": True,
            "scheduler": True,
        }
    with admin_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE fea.cloud_observations SET "
                "compensated_at=clock_timestamp()-interval '7 minutes',"
                "queue_verified_at=clock_timestamp()-interval '8 days'"
            )
        )
    with app_engine.begin() as connection:
        assert connection.scalar(text("SELECT fea.cloud_readiness()")) == {
            "accepting": False,
            "queue": False,
            "scheduler": False,
        }
