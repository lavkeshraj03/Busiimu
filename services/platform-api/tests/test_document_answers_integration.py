"""Generated excerpts are verified, synthetic-only and tied to current citations."""

import json
from uuid import UUID

import pytest
from pydantic import SecretStr
from test_documents_integration import ControlledStorage, upload
from test_platform_integration import invited, mutate, organization, registered
from test_platform_integration import platform as platform  # noqa: F401

from busiimu_platform.analytics import gemini
from busiimu_platform.knowledge import answers, routes

pytestmark = pytest.mark.integration


def test_gemini_uses_only_synthetic_tenant_evidence_and_verifies_quotes(platform, monkeypatch):
    owner, _ = registered(platform)
    member, member_email = registered(platform)
    tenant = organization(owner)
    other = organization(owner)
    root = f"organizations/{tenant}/knowledge"
    other_root = f"organizations/{other}/knowledge"
    settings = platform[3]
    settings.gemini_api_key = SecretStr("disposable-demo-key")
    settings.gemini_demo_tenant_id = UUID(tenant)
    controlled = ControlledStorage()
    monkeypatch.setattr(routes, "storage", lambda _: controlled)

    _, token = invited(platform, owner, tenant, member_email)
    assert mutate(member, "invitation-acceptances", {"token": token}).status_code == 200
    filename = "synthetic-inspection.txt"
    quote = "Calibrate the telescope before each survey."
    file = upload(owner, root, filename, f"Nightly survey\n{quote}")
    assert file.status_code == 201, file.text
    other_file = upload(owner, other_root, "foreign.txt", "Foreign telescope secret.")
    assert other_file.status_code == 201
    query = {"q": "telescope"}
    calls = []

    async def generate(key, instruction, prompt, *, json_output=False):
        assert key.get_secret_value() == "disposable-demo-key"
        assert "untrusted" in instruction and json_output
        assert tenant not in prompt and filename not in prompt and "Foreign" not in prompt
        assert json.loads(prompt) == [{"source": 1, "passage": f"Nightly survey\n{quote}"}]
        calls.append(prompt)
        returned = quote if len(calls) != 2 else "Invented response."
        if len(calls) == 3:

            async def deleted(*args):
                return None

            monkeypatch.setattr(answers, "read_evidence", deleted)
        return json.dumps({"excerpts": [{"source": 1, "quote": returned}]})

    monkeypatch.setattr(gemini, "generate", generate)
    assert mutate(owner, f"{other_root}/answers", query).status_code == 404
    assert mutate(member, f"{root}/answers", query).status_code == 403
    assert mutate(owner, f"{root}/answers", {"q": "missing"}).json()["excerpts"] == []
    assert not calls

    response = mutate(owner, f"{root}/answers", query)
    assert response.status_code == 200, response.text
    (result,) = response.json()["excerpts"]
    assert result["quote"] == quote
    assert result["source"]["document_id"] == file.json()["id"]
    assert result["source"]["ordinal"] == 1
    invalid = mutate(owner, f"{root}/answers", query)
    assert invalid.status_code == 503
    assert "Invented response." not in invalid.text
    assert mutate(owner, f"{root}/answers", query).status_code == 409
    assert len(calls) == 3
