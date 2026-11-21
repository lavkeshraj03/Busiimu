from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore", hide_input_in_errors=True)

    app_env: Literal["local", "test", "staging", "production"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    database_url: SecretStr
    redis_url: SecretStr
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    dependency_timeout_seconds: float = Field(default=2.0, gt=0, le=10)

    @field_validator("database_url")
    @classmethod
    def database_scheme(cls, value: SecretStr) -> SecretStr:
        parsed = urlsplit(value.get_secret_value())
        if (
            parsed.scheme != "postgresql+psycopg"
            or not parsed.hostname
            or not parsed.path.strip("/")
        ):
            raise ValueError("DATABASE_URL must be a PostgreSQL psycopg connection URL")
        return value

    @field_validator("redis_url")
    @classmethod
    def redis_scheme(cls, value: SecretStr) -> SecretStr:
        parsed = urlsplit(value.get_secret_value())
        if parsed.scheme not in {"redis", "rediss"} or not parsed.hostname:
            raise ValueError("REDIS_URL must be a Redis connection URL")
        return value

    @field_validator("cors_origins")
    @classmethod
    def explicit_origins(cls, values: list[str]) -> list[str]:
        for origin in values:
            parsed = urlsplit(origin)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.path
                or parsed.query
                or parsed.fragment
                or "*" in origin
            ):
                raise ValueError("CORS origins must be explicit HTTP(S) origins without paths")
        return values


# Phase 2 settings are separate so operational health can still be tested in isolation.
class PlatformSettings(Settings):
    web_origin: str = "http://localhost:3000"
    identity_database_url: SecretStr
    outbox_keys: SecretStr
    rate_key: SecretStr = Field(min_length=32)
    session_idle_seconds: int = Field(default=1800, ge=60)
    session_absolute_seconds: int = Field(default=43200, ge=300)
    reauth_seconds: int = Field(default=300, ge=30)
    pre_session_seconds: int = Field(default=600, ge=60)
    mail_delivery_enabled: bool = False
    module_entitlement_policy: Literal["disabled", "development"] = "disabled"
    gemini_api_key: SecretStr | None = None
    gemini_demo_tenant_id: UUID | None = None
    document_storage_endpoint: str = ""
    document_storage_bucket: str = "busiimu-documents"
    document_storage_region: str = "us-east-1"
    document_storage_access_key: SecretStr = Field(default=SecretStr(""))
    document_storage_secret_key: SecretStr = Field(default=SecretStr(""))
    document_scanner_host: str = ""
    document_scanner_port: int = Field(default=3310, ge=1, le=65535)

    @field_validator("gemini_api_key", "gemini_demo_tenant_id", mode="before")
    @classmethod
    def optional_gemini_setting(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("identity_database_url")
    @classmethod
    def identity_scheme(cls, value: SecretStr) -> SecretStr:
        return Settings.database_scheme(value)

    @field_validator("web_origin")
    @classmethod
    def origin_format(cls, value: str) -> str:
        Settings.explicit_origins([value])
        return value

    @property
    def secure_cookie(self) -> bool:
        return self.app_env not in {"local", "test"}

    @property
    def gemini_demo_enabled(self) -> bool:
        return (
            self.app_env in {"local", "test"}
            and self.gemini_demo_tenant_id is not None
            and self.gemini_api_key is not None
            and bool(self.gemini_api_key.get_secret_value().strip())
        )

    def validate_security(self) -> None:
        from cryptography.fernet import Fernet

        if self.module_entitlement_policy == "development" and self.app_env not in {
            "local",
            "test",
        }:
            raise ValueError("Development module entitlements require local/test environment")
        try:
            for key in self.outbox_keys.get_secret_value().split(","):
                Fernet(key.encode())
        except (ValueError, TypeError) as error:
            raise ValueError("OUTBOX_KEYS must contain valid encryption keys") from error
        origin = urlsplit(self.web_origin)
        if not self.secure_cookie and origin.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("HTTP development cookies require a loopback origin")
        if self.secure_cookie and origin.scheme != "https":
            raise ValueError("Nonlocal authentication requires HTTPS")
