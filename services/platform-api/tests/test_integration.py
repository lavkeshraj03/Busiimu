import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from busiimu_platform.config import Settings
from busiimu_platform.main import create_app

pytestmark = pytest.mark.integration


@pytest.fixture
def connections():
    if not os.environ.get("RUN_INTEGRATION"):
        pytest.skip("Set RUN_INTEGRATION=1 with migrated PostgreSQL/Redis")
    return Settings()


def test_real_dependencies_and_migration(connections):
    with TestClient(create_app(connections)) as client:
        response = client.get("/health/ready")
        assert response.status_code == 200, response.text


def test_runtime_role_has_no_ddl_or_elevated_privileges(connections):
    engine = create_engine(connections.database_url.get_secret_value())
    try:
        with engine.connect() as connection:
            flags = connection.execute(
                text(
                    "SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls "
                    "FROM pg_roles WHERE rolname = current_user"
                )
            ).one()
            assert not any(flags)
            assert connection.execute(text("SELECT id FROM platform.foundation")).scalar_one() == 1
            with pytest.raises(DBAPIError):
                connection.execute(text("CREATE TABLE public.forbidden (id integer)"))
            connection.rollback()
            with pytest.raises(DBAPIError):
                connection.execute(text("DELETE FROM platform.foundation"))
            connection.rollback()
    finally:
        engine.dispose()


def test_real_cache_outage_is_unready(connections):
    config = connections.model_copy(update={"dependency_timeout_seconds": 0.2})
    # A closed loopback port exercises the real Redis client's failure path.
    config = Settings(**{**config.model_dump(), "redis_url": "redis://127.0.0.1:1/0"})
    with TestClient(create_app(config)) as client:
        assert client.get("/health/ready").status_code == 503
        assert client.get("/health/live").status_code == 200


def test_real_database_outage_is_unready(connections):
    config = Settings(
        **{
            **connections.model_dump(),
            "database_url": "postgresql+psycopg://runtime:test@127.0.0.1:1/test",
            "dependency_timeout_seconds": 0.2,
        }
    )
    with TestClient(create_app(config)) as client:
        assert client.get("/health/ready").status_code == 503
        assert client.get("/health/live").status_code == 200
