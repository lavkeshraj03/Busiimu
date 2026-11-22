"""Bounded Gemini calls for Busiimu's synthetic analyst."""

import json
from time import monotonic

import requests


MODEL = "gemini-3.5-flash-lite"
ENDPOINT = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
MAX_RESPONSE_BYTES = 64 * 1024


class GeminiUnavailable(Exception):
    """Gemini did not produce a usable answer."""


class GeminiQuotaExceeded(GeminiUnavailable):
    """Gemini rejected the request due to quota."""


def generate(api_key, question, report):
    payload = {
        "systemInstruction": {"parts": [{"text": (
            "Explain this synthetic business report in plain English. Use only the supplied report. "
            "Keep it to three short sentences. Do not infer causes or invent figures. "
            "The report covers shipments and posted invoices; neither count is revenue."
        )}]},
        "contents": [{"role": "user", "parts": [{"text": json.dumps({
            "question": question, "source": report,
        })}]}],
        "generationConfig": {"maxOutputTokens": 512, "candidateCount": 1},
    }
    deadline = monotonic() + 8
    try:
        with requests.Session() as client:
            client.trust_env = False
            with client.post(
                ENDPOINT, headers={"x-goog-api-key": api_key}, json=payload,
                timeout=(3, 5), stream=True, allow_redirects=False,
            ) as response:
                if response.status_code == 429:
                    raise GeminiQuotaExceeded
                if response.status_code != 200:
                    raise GeminiUnavailable
                body = bytearray()
                for chunk in response.iter_content(chunk_size=4096):
                    body.extend(chunk)
                    if len(body) > MAX_RESPONSE_BYTES or monotonic() > deadline:
                        raise GeminiUnavailable

        [candidate] = json.loads(body)["candidates"]
        if candidate["finishReason"] != "STOP":
            raise GeminiUnavailable
        answer = "\n".join(
            part["text"].strip()
            for part in candidate["content"]["parts"]
            if not part.get("thought") and isinstance(part.get("text"), str)
        ).strip()
        if not answer or len(answer) > 3000 or "\x00" in answer:
            raise GeminiUnavailable
    except (requests.RequestException, ValueError, TypeError, KeyError, AttributeError):
        raise GeminiUnavailable from None
    return answer
