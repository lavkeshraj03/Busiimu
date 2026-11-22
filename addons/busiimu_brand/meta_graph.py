"""Read-only client for Meta's lead forms and submissions."""

import time

import requests


class MetaError(Exception):
    """A provider failure safe to translate into a generic user message."""


class MetaGraph:
    base_url = "https://graph.facebook.com/v25.0"

    def __init__(self, token, proof=None):
        self.token = token
        self.proof = proof
        self.deadline = time.monotonic() + 22

    def get(self, endpoint, **query):
        if self.proof:
            query["appsecret_proof"] = self.proof
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise MetaError("timeout")
        try:
            response = requests.get(
                f"{self.base_url}/{endpoint}",
                params=query,
                headers={"Authorization": f"Bearer {self.token}"},
                timeout=min(8, remaining),
                allow_redirects=False,
            )
            body = response.json()
        except (requests.RequestException, ValueError):
            raise MetaError("unreachable") from None
        if not isinstance(body, dict):
            raise MetaError("invalid_response")
        if response.status_code != 200 or "error" in body:
            error = body.get("error")
            code = error.get("code") if isinstance(error, dict) else None
            if code in (10, 102, 190, 200) or response.status_code in (401, 403):
                raise MetaError("permission")
            raise MetaError("unreachable")
        return body

    def records(self, endpoint, **query):
        after = None
        for _ in range(100):
            body = self.get(endpoint, limit=100, **query, **({"after": after} if after else {}))
            records = body.get("data")
            if not isinstance(records, list) or any(not isinstance(row, dict) for row in records):
                raise MetaError("invalid_response")
            yield from records
            paging = body.get("paging") or {}
            if not isinstance(paging, dict):
                raise MetaError("invalid_response")
            if not paging.get("next"):
                return
            cursors = paging.get("cursors")
            cursor = cursors.get("after") if isinstance(cursors, dict) else None
            if not isinstance(cursor, str) or not cursor or cursor == after:
                raise MetaError("invalid_response")
            # Use the opaque cursor only. Never follow URLs provided in responses.
            after = cursor
        raise MetaError("pagination_limit")
