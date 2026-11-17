import pytest
from pydantic import ValidationError

from busiimu_platform.config import Settings


def test_missing_connections_fail(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    "field,value",
    [
        ("app_env", "unknown"),
        ("log_level", "TRACE"),
        ("database_url", "sqlite:///local.db"),
        ("redis_url", "https://cache"),
        ("cors_origins", ["*"]),
        ("cors_origins", ["https://example.org/path"]),
        ("dependency_timeout_seconds", 0),
    ],
)
def test_invalid_configuration_fails(settings, field, value):
    data = settings.model_dump()
    data[field] = value
    with pytest.raises(ValidationError):
        Settings(**data)


def test_connection_secrets_are_hidden(settings):
    assert "runtime:test" not in repr(settings)
