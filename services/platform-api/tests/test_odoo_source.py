"""Keep connector destinations deployment-bound and TLS-protected."""

from uuid import UUID

import pytest
from pydantic import ValidationError

from busiimu_platform.integrations.odoo import OdooSettings


def settings(origin: str, environment="test") -> OdooSettings:
    return OdooSettings(
        app_env=environment,
        odoo_tenant_id=UUID(int=1),
        odoo_origin=origin,
        odoo_database="fixture",
        odoo_api_key="DisposableTestKeyOnly012345",
    )


@pytest.mark.parametrize(
    "origin",
    [
        "http://example.test",
        "https://user:secret@example.test",
        "https://example.test/anything",
        "https://example.test?target=different",
        "https://example.test:invalid",
        "file:///tmp/config",
    ],
)
def test_invalid_source_is_rejected(origin):
    with pytest.raises(ValidationError):
        settings(origin)


def test_loopback_requires_test_or_local_and_fingerprint_is_stable():
    with pytest.raises(ValidationError):
        settings("http://127.0.0.1:8069", "production")
    assert (
        settings("https://ODOO.example.test:443/").source
        == settings("https://odoo.example.test").source
    )
