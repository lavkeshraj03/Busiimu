import pytest

from busiimu_platform.config import Settings


@pytest.fixture
def settings() -> Settings:
    return Settings(
        app_env="test",
        database_url="postgresql+psycopg://runtime:test@localhost/test",
        redis_url="redis://localhost:6379/0",
        _env_file=None,
    )
