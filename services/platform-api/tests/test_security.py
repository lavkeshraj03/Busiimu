import asyncio

import pytest
from fastapi import HTTPException
from pydantic import SecretStr, ValidationError

from busiimu_platform.config import PlatformSettings
from busiimu_platform.notifications.worker import MailSettings
from busiimu_platform.security import Passwords, digest, email, password, token


def test_password_hash_and_email_policy():
    async def exercise():
        passwords = Passwords()
        hashed = await passwords.hash(" Many spaces are allowed ")
        assert "$argon2id$v=19$m=19456,t=2,p=1$" in hashed
        assert (await passwords.verify(" Many spaces are allowed ", hashed))[0]
        assert not (await passwords.verify("Many spaces are allowed", hashed))[0]
        assert not (await passwords.verify("Unknown account password", None))[0]

    asyncio.run(exercise())
    assert email(" Test+alias@Example.COM ")[1] == "test+alias@example.com"
    assert email("t.est@example.com")[1] != email("test@example.com")[1]
    for value in ["a" * 14, "a" * 129]:
        with pytest.raises(HTTPException):
            password(value)
    assert len(token()) >= 43 and digest(token()) != digest(token())


def platform_settings(**overrides):
    return PlatformSettings(
        database_url="postgresql+psycopg://busiimu_runtime@db/test",
        identity_database_url="postgresql+psycopg://busiimu_identity_runtime@db/test",
        redis_url="redis://cache/0",
        outbox_keys="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
        rate_key="synthetic-key-at-least-32-bytes-long",
        **overrides,
    )


@pytest.mark.parametrize(
    "environment,origin",
    [("production", "http://localhost:3000"), ("local", "https://external.example")],
)
def test_insecure_cookie_configuration_fails(environment, origin):
    settings = platform_settings(app_env=environment, web_origin=origin)
    with pytest.raises(ValueError):
        settings.validate_security()


def test_nonlocal_cookies_and_mail_require_tls():
    settings = platform_settings(app_env="production", web_origin="https://app.example.com")
    settings.validate_security()
    assert settings.secure_cookie
    with pytest.raises(ValidationError):
        MailSettings(
            app_env="production",
            mail_database_url=SecretStr("postgresql+psycopg://mail@db/test"),
            outbox_keys=settings.outbox_keys,
            smtp_host="smtp.example.com",
            smtp_security="plain",
        )
