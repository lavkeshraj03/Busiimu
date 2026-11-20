"""Bounded, read-only client for a deployment-approved Odoo 19 JSON-2 source."""

import asyncio
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from fastapi import HTTPException
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StrictBool,
    TypeAdapter,
    ValidationError,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from busiimu_platform.security import digest

PAGE_SIZE = 50
MAX_BYTES = 64 * 1024


class OdooSettings(BaseSettings):
    model_config = SettingsConfigDict(
        extra="ignore", hide_input_in_errors=True, env_ignore_empty=True
    )
    app_env: Literal["local", "test", "staging", "production"] = "local"
    odoo_tenant_id: UUID | None = None
    odoo_origin: str | None = None
    odoo_database: Annotated[str, Field(pattern=r"^[a-zA-Z0-9_.-]{1,63}$")] | None = None
    odoo_api_key: SecretStr | None = None

    @model_validator(mode="after")
    def validate_source(self) -> "OdooSettings":
        configured = (self.odoo_tenant_id, self.odoo_origin, self.odoo_database, self.odoo_api_key)
        if not any(configured):
            return self
        if not all(configured):
            raise ValueError("Configure all Odoo connector fields together")
        assert self.odoo_origin and self.odoo_api_key
        origin = urlsplit(self.odoo_origin)
        _ = origin.port
        if (
            not origin.hostname
            or origin.username
            or origin.password
            or origin.query
            or origin.fragment
            or origin.path not in {"", "/"}
        ):
            raise ValueError("Odoo origin must be a fixed host without credentials or a path")
        loopback_test = self.app_env in {"local", "test"} and origin.hostname in {
            "localhost",
            "127.0.0.1",
            "::1",
        }
        if origin.scheme != "https" and not (loopback_test and origin.scheme == "http"):
            raise ValueError("Odoo origin requires HTTPS except for loopback tests")
        token = self.odoo_api_key.get_secret_value()
        if not 16 <= len(token) <= 256 or not token.isascii() or not token.isalnum():
            raise ValueError("Invalid Odoo key format")
        return self

    @property
    def source(self) -> str:
        parsed = urlsplit(self.odoo_origin or "")
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        return digest(f"{parsed.scheme}|{parsed.hostname}|{port}|{self.odoo_database}")


class Partner(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    id: Annotated[int, Field(strict=True, gt=0, le=2147483647)]
    name: Annotated[str, Field(max_length=512)]
    is_company: StrictBool
    email: Annotated[str, Field(max_length=512)] | Literal[False]
    phone: Annotated[str, Field(max_length=256)] | Literal[False]


PARTNERS = TypeAdapter(list[Partner])


async def fetch(settings: OdooSettings, cursor: int) -> list[Partner]:
    assert settings.odoo_origin and settings.odoo_api_key and settings.odoo_database
    target = settings.odoo_origin.rstrip("/") + "/json/2/res.partner/search_read"
    try:
        async with (
            asyncio.timeout(8),
            httpx.AsyncClient(
                timeout=5,
                follow_redirects=False,
                trust_env=False,
            ) as client,
        ):
            async with client.stream(
                "POST",
                target,
                headers={
                    "Authorization": "Bearer " + settings.odoo_api_key.get_secret_value(),
                    "X-Odoo-Database": settings.odoo_database,
                    "Accept": "application/json",
                },
                json={
                    "domain": [["active", "=", True], ["id", ">", cursor]],
                    "fields": ["id", "name", "is_company", "email", "phone"],
                    "order": "id asc",
                    "limit": PAGE_SIZE,
                },
            ) as response:
                response.raise_for_status()
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > MAX_BYTES:
                        raise ValueError("Odoo response exceeded the batch budget")
        partners = PARTNERS.validate_json(bytes(data))
        ids = [p.id for p in partners]
        if len(ids) > PAGE_SIZE or ids != sorted(set(ids)) or any(i <= cursor for i in ids):
            raise ValueError("Unexpected Odoo result order")
        return partners
    except (TimeoutError, httpx.HTTPError, ValueError, ValidationError):
        raise HTTPException(503, "Odoo contact source is temporarily unavailable") from None
