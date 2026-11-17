import asyncio
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from fastapi import HTTPException
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    session_id: UUID
    email: str
    csrf: str
    status: str
    recent: bool
    expires_at: datetime


def now() -> datetime:
    return datetime.now(UTC)


def token() -> str:
    return secrets.token_urlsafe(32)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def email(value: str) -> tuple[str, str]:
    try:
        normalized = validate_email(value.strip(), check_deliverability=False).normalized
    except EmailNotValidError as error:
        raise HTTPException(422, "Invalid email address") from error
    return normalized, normalized.casefold()


def password(value: str) -> str:
    if not 15 <= len(value) <= 128:
        raise HTTPException(422, "Password must have 15 to 128 characters")
    return value


class Passwords:
    def __init__(self) -> None:
        self.hasher = PasswordHash((Argon2Hasher(time_cost=2, memory_cost=19456, parallelism=1),))
        self.dummy = self.hasher.hash(token())
        self.limit = asyncio.Semaphore(2)

    async def hash(self, value: str) -> str:
        async with self.limit:
            return await asyncio.to_thread(self.hasher.hash, password(value))

    async def verify(self, value: str, stored: str | None) -> tuple[bool, str | None]:
        async with self.limit:
            if len(value) > 128:
                return False, None
            result = await asyncio.to_thread(
                self.hasher.verify_and_update, value, stored or self.dummy
            )
            return result if stored else (False, None)


async def actor(connection: AsyncConnection, user_id: UUID) -> None:
    await connection.execute(
        text("SELECT set_config('app.actor_id',:actor,true)"), {"actor": str(user_id)}
    )


async def tenant(connection: AsyncConnection, tenant_id: UUID) -> None:
    await connection.execute(
        text("SELECT set_config('app.tenant_id',:tenant,true)"), {"tenant": str(tenant_id)}
    )


def require(condition: Any, status: int = 403, message: str = "Access denied") -> None:
    if not condition:
        raise HTTPException(status, message)


def equal(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode(), right.encode())
