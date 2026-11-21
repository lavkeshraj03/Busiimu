"""Document search, tenant isolation and storage recovery on disposable PostgreSQL."""

import os
import socket
import time
import urllib.error
import urllib.request
from uuid import uuid4

import pytest
from test_contacts_integration import get
from test_platform_integration import invited, mutate, organization, registered
from test_platform_integration import platform as platform  # noqa: F401

from busiimu_platform.knowledge import routes
from busiimu_platform.knowledge.storage import StorageUnavailable, UnsafeDocument

pytestmark = pytest.mark.integration


class ControlledStorage:
    def __init__(self):
        self.objects = {}
        self.fail_put = False
        self.fail_delete = False

    async def scan(self, data):
        if b"synthetic-scanner-rejection" in data:
            raise UnsafeDocument

    async def put(self, tenant, document, data):
        self.objects[(str(tenant), str(document))] = data
        if self.fail_put:
            raise StorageUnavailable

    async def delete(self, tenant, document):
        if self.fail_delete:
            raise StorageUnavailable
        self.objects.pop((str(tenant), str(document)), None)


def upload(client, path, filename, body, key=None):
    return mutate(
        client,
        f"{path}/documents",
        {"filename": filename, "text": body},
        **{"Idempotency-Key": key or uuid4().hex},
    )


def test_search_citations_and_recovery_stay_tenant_scoped(platform, monkeypatch):
    controlled = ControlledStorage()
    monkeypatch.setattr(routes, "storage", lambda _: controlled)
    owner, _ = registered(platform)
    other, email = registered(platform)
    tenant = organization(owner)
    foreign = organization(other)
    path = f"organizations/{tenant}/knowledge"
    other_path = f"organizations/{foreign}/knowledge"
    query = "search?q=inventory+reconciliation"
    assert get(other, f"{path}/{query}").status_code == 404
    _, token = invited(platform, owner, tenant, email)
    assert mutate(other, "invitation-acceptances", {"token": token}).status_code == 200
    assert get(other, f"{path}/{query}").status_code == 403
    assert upload(other, path, "private.txt", "forbidden").status_code == 403
    assert upload(owner, path, "unsafe.txt", "synthetic-scanner-rejection").status_code == 422
    assert upload(owner, path, "binary.pdf", "invalid format").status_code == 422
    assert get(owner, f"{path}/documents").json()["items"] == []

    key = uuid4().hex
    original = "Inventory reconciliation\r\nCompare counts at the east warehouse."
    controlled.fail_put = True
    assert upload(owner, path, "inventory.txt", original, key).status_code == 503
    pending = get(owner, f"{path}/documents").json()["items"][0]
    assert pending["state"] == "pending"
    assert get(owner, f"{path}/{query}").json() == []
    assert upload(owner, path, "inventory.txt", "unrelated", key).status_code == 409

    controlled.fail_put = False
    response = upload(owner, path, "inventory.txt", original, key)
    assert response.status_code == 201, response.text
    record = response.json()
    assert record["id"] == pending["id"] and record["state"] == "ready"
    assert upload(owner, path, "inventory.txt", original, key).json() == record
    assert controlled.objects[(tenant, record["id"])] == original.encode()
    assert upload(other, other_path, "unrelated.txt", "Inventory forecasts").status_code == 201
    assert get(other, f"{other_path}/{query}").json() == []

    found = get(owner, f"{path}/{query}").json()
    assert len(found) == 1
    cite = f"documents/{record['id']}/chunks/{found[0]['ordinal']}"
    assert get(owner, f"{path}/{cite}").json() == found[0]
    assert found[0]["first_line"] == 1 and found[0]["line_count"] == 2
    assert found[0]["document_id"] == record["id"]
    assert get(other, f"{other_path}/{cite}").status_code == 404
    assert get(other, f"{path}/{cite}").status_code == 403

    delete = f"{path}/documents/{record['id']}"
    controlled.fail_delete = True
    assert mutate(owner, delete, method="DELETE").status_code == 503
    assert get(owner, f"{path}/{cite}").status_code == 404
    assert get(owner, f"{path}/{query}").json() == []
    controlled.fail_delete = False
    assert mutate(owner, delete, method="DELETE").status_code == 204
    assert mutate(owner, delete, method="DELETE").status_code == 204
    assert (tenant, record["id"]) not in controlled.objects
    assert get(owner, f"{path}/documents").json()["total"] == 0
    assert upload(owner, path, "inventory.txt", original, key).status_code == 409
    assert {
        row["action"]
        for row in get(owner, f"organizations/{tenant}/audit-events").json()["items"]
        if row["resource_id"] == record["id"]
    } == {
        "knowledge.document.reserved",
        "knowledge.document.indexed",
        "knowledge.document.deletion_started",
        "knowledge.document.deleted",
    }


def test_disposable_scanner_and_object_store(platform):
    if os.environ.get("RUN_DOCUMENT_PROVIDERS") != "1":
        pytest.skip("Disposable ClamAV and S3Mock services required")
    settings = platform[3]
    assert settings.app_env == "test"
    assert settings.document_storage_endpoint == "http://127.0.0.1:9090"
    assert settings.document_scanner_host == "127.0.0.1"
    deadline = time.monotonic() + 150
    while True:
        try:
            with (
                urllib.request.urlopen(
                    f"{settings.document_storage_endpoint}/{settings.document_storage_bucket}",
                    timeout=1,
                ),
                socket.create_connection(
                    (settings.document_scanner_host, 3310), timeout=1
                ) as scanner,
            ):
                scanner.sendall(b"zPING\0")
                if scanner.recv(16) == b"PONG\0":
                    break
        except (OSError, urllib.error.URLError):
            pass
        assert time.monotonic() < deadline, "Disposable document dependencies did not start"
        time.sleep(1)
    owner, _ = registered(platform)
    tenant = organization(owner)
    path = f"organizations/{tenant}/knowledge"
    response = upload(owner, path, "fixture.txt", "Disposable telescope maintenance record.")
    assert response.status_code == 201, response.text
    record = response.json()
    assert get(owner, f"{path}/search?q=telescope").json()[0]["document_id"] == record["id"]
    object_url = (
        f"{settings.document_storage_endpoint}/{settings.document_storage_bucket}"
        f"/{tenant}/{record['id']}.txt"
    )
    with urllib.request.urlopen(object_url, timeout=2) as stored:
        assert stored.read() == b"Disposable telescope maintenance record."
    assert mutate(owner, f"{path}/documents/{record['id']}", method="DELETE").status_code == 204
    with pytest.raises(urllib.error.HTTPError, match="404"):
        urllib.request.urlopen(object_url, timeout=2)
