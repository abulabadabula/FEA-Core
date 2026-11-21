"""Real PL/pgSQL logic with local stubs for provider extension APIs.

This validates idempotency/collision/rollback behavior, not actual pg_cron or
pg_net installation. The runner admits only a disposable loopback database.
"""

from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

pytestmark = pytest.mark.postgres
DEPLOY = Path(__file__).resolve().parents[3] / "deploy"
NAME = "fea_core_compensation_lokiupxjwajjrpafcweu_v1"
SECRET = "fea_core_compensation_key_lokiupxjwajjrpafcweu_v1"


def script(connection, name):
    # Portable PostgreSQL has neither provider extension. Exercise every other
    # statement verbatim against transaction-local schemas with matching APIs.
    value = "\n".join(
        line
        for line in (DEPLOY / name).read_text().splitlines()
        if not line.startswith("CREATE EXTENSION")
    )
    connection.exec_driver_sql(value, execution_options={"no_parameters": True})


@pytest.fixture
def db(admin_engine):
    with admin_engine.connect() as connection:
        transaction = connection.begin()
        connection.exec_driver_sql("""
            CREATE ROLE fea_core_worker NOLOGIN NOSUPERUSER NOBYPASSRLS;
            CREATE SCHEMA cron;
            CREATE TABLE cron.job(jobid bigserial PRIMARY KEY,jobname text UNIQUE,
                schedule text,command text,database text DEFAULT current_database(),
                username text DEFAULT current_user,active boolean DEFAULT true);
            CREATE FUNCTION cron.schedule(text,text,text) RETURNS bigint
            LANGUAGE SQL AS $$
                INSERT INTO cron.job(jobname,schedule,command) VALUES($1,$2,$3) RETURNING jobid
            $$;
            CREATE FUNCTION cron.unschedule(bigint) RETURNS boolean LANGUAGE SQL AS $$
                DELETE FROM cron.job WHERE jobid=$1 RETURNING true
            $$;
            CREATE SCHEMA vault;
            CREATE TABLE vault.secrets(id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
                name text UNIQUE,secret text,description text);
            CREATE VIEW vault.decrypted_secrets AS
                SELECT id,name,secret AS decrypted_secret,description FROM vault.secrets;
            CREATE FUNCTION vault.create_secret(text,text,text) RETURNS uuid LANGUAGE SQL AS $$
                INSERT INTO vault.secrets(secret,name,description) VALUES($1,$2,$3) RETURNING id
            $$;
            SELECT cron.schedule('unrelated-job','0 0 * * *','SELECT 1');
            SELECT vault.create_secret(
                'TEST_ONLY_EXISTING_SECRET','unrelated-key','existing owner');
        """)
        yield connection
        transaction.rollback()


def provision(db):
    script(db, "cloud-cron-prepare.sql")
    return db.scalar(
        text("SELECT fea._provision_compensation_secret_v1(:token)"), {"token": "A" * 43}
    )


def test_install_twice_and_rollback_twice_preserve_unrelated_resources(db):
    provision(db)
    script(db, "cloud-cron.sql")
    first = db.scalar(text("SELECT jobid FROM cron.job WHERE jobname=:name"), {"name": NAME})
    script(db, "cloud-cron.sql")
    assert first == db.scalar(
        text("SELECT jobid FROM cron.job WHERE jobname=:name"), {"name": NAME}
    )
    assert db.scalar(text("SELECT count(*) FROM cron.job")) == 2
    assert (
        db.scalar(text("SELECT to_regprocedure('fea._provision_compensation_secret_v1(text)')"))
        is None
    )
    script(db, "cloud-cron-rollback.sql")
    script(db, "cloud-cron-rollback.sql")
    assert list(db.scalars(text("SELECT jobname FROM cron.job"))) == ["unrelated-job"]
    assert list(db.scalars(text("SELECT name FROM vault.secrets"))) == ["unrelated-key"]


def test_conflicting_cron_name_is_never_replaced(db):
    provision(db)
    db.execute(text("SELECT cron.schedule(:name,'0 1 * * *','SELECT 42')"), {"name": NAME})
    with pytest.raises(DBAPIError), db.begin_nested():
        script(db, "cloud-cron.sql")
    assert (
        db.scalar(text("SELECT command FROM cron.job WHERE jobname=:name"), {"name": NAME})
        == "SELECT 42"
    )
    assert db.scalar(text("SELECT count(*) FROM vault.secrets")) == 2


def test_bootstrap_cannot_replace_a_different_existing_secret(db):
    secret_id = provision(db)
    assert secret_id == db.scalar(
        text("SELECT fea._provision_compensation_secret_v1(:token)"), {"token": "A" * 43}
    )
    with pytest.raises(DBAPIError), db.begin_nested():
        db.execute(
            text("SELECT fea._provision_compensation_secret_v1(:token)"), {"token": "B" * 43}
        )
    assert (
        db.scalar(text("SELECT secret FROM vault.secrets WHERE name=:name"), {"name": SECRET})
        == "A" * 43
    )


def test_rollback_rejects_ownership_or_config_conflicts_before_deleting_secret(db):
    provision(db)
    script(db, "cloud-cron.sql")
    db.execute(text("UPDATE cron.job SET command='SELECT 99' WHERE jobname=:name"), {"name": NAME})
    with pytest.raises(DBAPIError), db.begin_nested():
        script(db, "cloud-cron-rollback.sql")
    assert (
        db.scalar(text("SELECT count(*) FROM vault.secrets WHERE name=:name"), {"name": SECRET})
        == 1
    )
    assert db.scalar(text("SELECT count(*) FROM cron.job")) == 2
