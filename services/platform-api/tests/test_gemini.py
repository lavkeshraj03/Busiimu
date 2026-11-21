"""The Gemini adapter keeps credentials in headers and bounds provider output."""

import asyncio
import json

import httpx
import pytest
from pydantic import SecretStr

from busiimu_platform.analytics import gemini


def generate(handler, *, json_output=False):
    return asyncio.run(
        gemini.generate(
            SecretStr("disposable-key"),
            "Synthetic data only",
            "Report",
            transport=httpx.MockTransport(handler),
            json_output=json_output,
        )
    )


@pytest.mark.parametrize("json_output", (False, True))
def test_gemini_uses_one_text_only_generation(json_output):
    def respond(request):
        assert str(request.url) == gemini.ENDPOINT
        assert request.headers["x-goog-api-key"] == "disposable-key"
        body = json.loads(request.content)
        assert "tools" not in body
        assert body["generationConfig"]["maxOutputTokens"] == 768
        assert body["generationConfig"].get("responseMimeType") == (
            "application/json" if json_output else None
        )
        assert body["contents"][0]["parts"][0]["text"] == "Report"
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {
                            "parts": [{"text": "internal", "thought": True}, {"text": "Answer"}]
                        },
                    }
                ]
            },
        )

    assert generate(respond, json_output=json_output) == "Answer"


@pytest.mark.parametrize(
    ("status", "content"),
    [
        (302, b""),
        (401, b"credential details"),
        (200, b"{}"),
        (200, b"x" * 66000),
        (200, b'{"candidates":[{"finishReason":"MAX_TOKENS","content":{"parts":[{"text":"x"}]}}]}'),
    ],
)
def test_provider_failures_have_no_upstream_details(status, content):
    with pytest.raises(gemini.GeminiUnavailable) as failure:
        generate(lambda request: httpx.Response(status, content=content))
    assert not str(failure.value)


def test_quota_rejection_is_distinct():
    with pytest.raises(gemini.GeminiQuotaExceeded):
        generate(lambda request: httpx.Response(429))
