import asyncio
from collections.abc import Awaitable, Callable
from typing import cast

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from busiimu_platform.config import Settings

Check = Callable[[], Awaitable[None]]


class Dependencies:
    def __init__(self, settings: Settings) -> None:
        self.engine: AsyncEngine = create_async_engine(
            settings.database_url.get_secret_value(),
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=5,
            hide_parameters=True,
            connect_args={"connect_timeout": 2},
        )
        self.redis = Redis.from_url(
            settings.redis_url.get_secret_value(),
            socket_connect_timeout=settings.dependency_timeout_seconds,
            socket_timeout=settings.dependency_timeout_seconds,
        )
        self.timeout = settings.dependency_timeout_seconds

    async def database(self) -> None:
        async with self.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
            # Readiness also requires the controlled baseline migration.
            await connection.execute(text("SELECT 1 FROM platform.foundation LIMIT 1"))

    async def cache(self) -> None:
        await cast(Awaitable[bool], self.redis.ping())

    async def readiness(self) -> bool:
        return all(
            await asyncio.gather(
                bounded_check(self.database, self.timeout), bounded_check(self.cache, self.timeout)
            )
        )

    async def close(self) -> None:
        await self.redis.aclose()
        await self.engine.dispose()


async def bounded_check(check: Check, deadline_seconds: float) -> bool:
    try:
        async with asyncio.timeout(deadline_seconds):
            await check()
        return True
    except Exception:
        # Diagnostic exception strings can contain credentials; never return or log them.
        return False
