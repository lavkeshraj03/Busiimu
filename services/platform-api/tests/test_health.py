import asyncio
import json
import logging
from io import StringIO

import pytest
from fastapi.testclient import TestClient

from busiimu_platform.dependencies import bounded_check
from busiimu_platform.main import create_app
from busiimu_platform.observability import JsonFormatter


async def healthy():
    return True


async def unhealthy():
    return False


def test_live_and_ready(settings):
    with TestClient(create_app(settings, healthy)) as client:
        assert client.get("/health/live").json() == {"status": "ok"}
        response = client.get("/health/ready")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert response.headers["cache-control"] == "no-store"


def test_unready_is_safe_and_correlated(settings):
    with TestClient(create_app(settings, unhealthy)) as client:
        response = client.get("/health/ready", headers={"X-Request-ID": "check_123"})
        assert response.status_code == 503
        assert response.json() == {
            "error": {
                "code": "dependencies_unavailable",
                "message": "Service is not ready",
                "details": [],
            },
            "request_id": "check_123",
        }
        assert response.headers["x-request-id"] == "check_123"
        assert client.get("/health/live").status_code == 200


@pytest.mark.parametrize("supplied", ["a" * 65, "bad id", "<script>"])
def test_untrusted_request_id_is_replaced(settings, supplied):
    with TestClient(create_app(settings, healthy)) as client:
        response = client.get("/health/live", headers={"x-request-id": supplied})
        assert len(response.headers["x-request-id"]) == 32
        assert response.headers["x-request-id"] != supplied


def test_unknown_route_and_method_use_error_envelope(settings):
    with TestClient(create_app(settings, healthy)) as client:
        missing = client.get("/api/v1/organizations")
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "resource_not_found"
        assert client.post("/health/live").status_code == 405


def test_internal_failure_is_redacted(settings):
    async def broken():
        raise RuntimeError("postgresql://user:private-password@private-host")

    with TestClient(create_app(settings, broken)) as client:
        response = client.get("/health/ready")
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "internal_error"
        assert "private" not in response.text
        assert response.headers["x-request-id"] == response.json()["request_id"]


def test_cors_and_openapi(settings):
    with TestClient(create_app(settings, healthy)) as client:
        allowed = client.get("/health/live", headers={"origin": "http://localhost:3000"})
        denied = client.get("/health/live", headers={"origin": "https://untrusted.example"})
        assert allowed.headers["access-control-allow-origin"] == "http://localhost:3000"
        assert "access-control-allow-origin" not in denied.headers
        schema = client.get("/api/v1/openapi.json").json()
        assert set(schema["paths"]) == {"/health/live", "/health/ready"}
        assert "503" in schema["paths"]["/health/ready"]["get"]["responses"]


def test_dependency_failure_and_timeout_are_bounded():
    async def fail():
        raise RuntimeError("secret connection failure")

    async def hang():
        await asyncio.sleep(60)

    assert asyncio.run(bounded_check(fail, 0.01)) is False
    assert asyncio.run(bounded_check(hang, 0.01)) is False


def test_log_is_json_and_does_not_include_exception_payload():
    output = StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("busiimu.test")
    logger.handlers = [handler]
    logger.propagate = False
    logger.setLevel(logging.INFO)
    try:
        raise RuntimeError("private-password")
    except RuntimeError:
        logger.info("request_completed", extra={"request_id": "safe_id"}, exc_info=True)
    record = json.loads(output.getvalue())
    assert record["request_id"] == "safe_id"
    assert "private-password" not in output.getvalue()
