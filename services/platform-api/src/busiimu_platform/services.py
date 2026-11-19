import asyncio
import hashlib
import hmac
from collections.abc import Awaitable
from typing import cast

from fastapi import HTTPException
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from busiimu_platform.config import PlatformSettings
from busiimu_platform.module_engine.registry import Registry
from busiimu_platform.security import Passwords


class Services:
    def __init__(self, settings: PlatformSettings) -> None:
        settings.validate_security()
        self.settings = settings
        self.identity = create_async_engine(
            settings.identity_database_url.get_secret_value(),
            pool_pre_ping=True,
            hide_parameters=True,
            pool_size=5,
        )
        self.tenancy = create_async_engine(
            settings.database_url.get_secret_value(),
            pool_pre_ping=True,
            hide_parameters=True,
            pool_size=5,
        )
        self.redis = Redis.from_url(
            settings.redis_url.get_secret_value(),
            decode_responses=True,
            socket_timeout=2,
            socket_connect_timeout=2,
        )
        self.passwords = Passwords()

    async def identity_ready(self) -> bool:
        try:
            async with asyncio.timeout(self.settings.dependency_timeout_seconds):
                async with self.identity.connect() as connection:
                    await connection.execute(text("SELECT id FROM identity.sessions LIMIT 0"))
            return True
        except (SQLAlchemyError, TimeoutError):
            return False

    async def module_registry(self, connection: AsyncConnection | None = None) -> Registry:
        from busiimu_platform.module_engine.release import release_registry

        if connection is None:
            async with self.tenancy.connect() as owned:
                return await self.module_registry(owned)
        revisions: list[str] = list(
            (
                await connection.execute(
                    text("SELECT revision FROM platform.module_schema_revisions")
                )
            )
            .scalars()
            .all()
        )
        if not {
            "0003_module_engine",
            "0004_workspace_notes",
            "0005_module_lifecycle",
            "0006_module_updates",
            "0007_workspace_notes_category",
        } <= set(revisions):
            raise HTTPException(503, "Module schema is unavailable")
        return release_registry(frozenset(revisions))

    async def close(self) -> None:
        await self.redis.aclose()
        await self.identity.dispose()
        await self.tenancy.dispose()

    async def rate(self, action: str, subject: str, maximum: int, seconds: int) -> None:
        hashed = hmac.new(
            self.settings.rate_key.get_secret_value().encode(), subject.encode(), hashlib.sha256
        ).hexdigest()
        key = f"security:rate:{action}:{hashed}"
        try:
            result = await cast(
                Awaitable[int],
                self.redis.eval(
                    """local n=redis.call('INCR',KEYS[1]);
                if n==1 then redis.call('EXPIRE',KEYS[1],ARGV[1]) end; return n""",
                    1,
                    key,
                    str(seconds),
                ),
            )
        except RedisError as error:
            raise HTTPException(503, "Security checks unavailable") from error
        if int(result) > maximum:
            raise HTTPException(429, "Too many attempts", headers={"Retry-After": str(seconds)})
