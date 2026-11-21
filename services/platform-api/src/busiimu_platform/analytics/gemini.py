"""Bounded server-side calls to the Gemini Developer API."""

import asyncio

import httpx
from pydantic import BaseModel, SecretStr, ValidationError

MODEL = "gemini-3.5-flash-lite"
ENDPOINT = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
MAX_RESPONSE_BYTES = 64 * 1024


class GeminiUnavailable(Exception):
    """The provider did not return a usable text response."""


class GeminiQuotaExceeded(GeminiUnavailable):
    """The provider declined the request due to rate or quota limits."""


class Part(BaseModel):
    text: str = ""
    thought: bool = False


class Content(BaseModel):
    parts: list[Part]


class Candidate(BaseModel):
    finishReason: str
    content: Content


class Generation(BaseModel):
    candidates: list[Candidate]


async def generate(
    api_key: SecretStr,
    instruction: str,
    prompt: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    json_output: bool = False,
) -> str:
    generation: dict[str, int | str] = {"maxOutputTokens": 768, "candidateCount": 1}
    if json_output:
        generation["responseMimeType"] = "application/json"
    payload = {
        "systemInstruction": {"parts": [{"text": instruction}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": generation,
    }
    try:
        async with (
            asyncio.timeout(8),
            httpx.AsyncClient(
                timeout=8, follow_redirects=False, trust_env=False, transport=transport
            ) as client,
        ):
            async with client.stream(
                "POST",
                ENDPOINT,
                headers={"x-goog-api-key": api_key.get_secret_value()},
                json=payload,
            ) as response:
                if response.status_code == 429:
                    raise GeminiQuotaExceeded
                response.raise_for_status()
                body = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=4096):
                    body.extend(chunk)
                    if len(body) > MAX_RESPONSE_BYTES:
                        raise GeminiUnavailable
        result = Generation.model_validate_json(body)
    except (TimeoutError, httpx.HTTPError, ValidationError):
        raise GeminiUnavailable from None
    if len(result.candidates) != 1 or result.candidates[0].finishReason != "STOP":
        raise GeminiUnavailable
    answer = "\n".join(
        part.text.strip() for part in result.candidates[0].content.parts if not part.thought
    ).strip()
    if not answer or len(answer) > 6000 or "\x00" in answer:
        raise GeminiUnavailable
    return answer
