"""Private deployment-bound storage and malware scanning."""

import asyncio
import re
from hashlib import sha256
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from botocore.auth import S3SigV4Auth  # type: ignore[import-untyped]
from botocore.awsrequest import AWSRequest  # type: ignore[import-untyped]
from botocore.credentials import Credentials  # type: ignore[import-untyped]
from pydantic import SecretStr


class StorageUnavailable(Exception):
    """The object store or scanner could not complete a request."""


class UnsafeDocument(Exception):
    """The scanner rejected the uploaded text."""


class Storage:
    def __init__(
        self,
        endpoint: str,
        bucket: str,
        region: str,
        access_key: SecretStr,
        secret_key: SecretStr,
        scanner_host: str,
        scanner_port: int,
        *,
        local: bool,
    ) -> None:
        url = urlsplit(endpoint)
        if (
            url.scheme not in {"https", "http"}
            or not url.hostname
            or url.username
            or url.password
            or url.path not in {"", "/"}
            or url.query
            or url.fragment
            or (url.scheme == "http" and not local)
            or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket)
            or not re.fullmatch(r"[a-z0-9-]{1,32}", region)
            or not access_key.get_secret_value().strip()
            or not secret_key.get_secret_value().strip()
            or not scanner_host
        ):
            raise StorageUnavailable
        self.endpoint = endpoint.rstrip("/")
        self.bucket = bucket
        self.signer = S3SigV4Auth(
            Credentials(access_key.get_secret_value(), secret_key.get_secret_value()), "s3", region
        )
        self.scanner_host = scanner_host
        self.scanner_port = scanner_port

    async def scan(self, data: bytes) -> None:
        try:
            async with asyncio.timeout(4):
                reader, writer = await asyncio.open_connection(
                    self.scanner_host, self.scanner_port, limit=512
                )
                try:
                    writer.write(b"zINSTREAM\0" + len(data).to_bytes(4, "big") + data + bytes(4))
                    await writer.drain()
                    response = await reader.readuntil(b"\0")
                finally:
                    writer.close()
        except (TimeoutError, OSError, EOFError, asyncio.LimitOverrunError):
            raise StorageUnavailable from None
        if response == b"stream: OK\0":
            return
        if response.startswith(b"stream: ") and response.endswith(b" FOUND\0"):
            raise UnsafeDocument
        raise StorageUnavailable

    async def _request(
        self,
        client: httpx.AsyncClient,
        method: str,
        tenant: UUID,
        document: UUID,
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, httpx.Headers]:
        url = f"{self.endpoint}/{self.bucket}/{tenant}/{document}.txt"
        request = AWSRequest(method=method, url=url, data=data, headers=headers)
        self.signer.add_auth(request)
        async with client.stream(
            method, url, headers=dict(request.headers.items()), content=data
        ) as response:
            return response.status_code, response.headers

    async def put(self, tenant: UUID, document: UUID, data: bytes) -> None:
        digest = sha256(data).hexdigest()
        try:
            async with (
                asyncio.timeout(3),
                httpx.AsyncClient(timeout=2, follow_redirects=False, trust_env=False) as client,
            ):
                status, _ = await self._request(
                    client,
                    "PUT",
                    tenant,
                    document,
                    data,
                    {
                        "Content-Type": "text/plain; charset=utf-8",
                        "If-None-Match": "*",
                        "x-amz-meta-sha256": digest,
                    },
                )
                if status == 200:
                    return
                if status == 412:
                    status, headers = await self._request(client, "HEAD", tenant, document)
                    if status == 200 and headers.get("x-amz-meta-sha256") == digest:
                        return
        except (TimeoutError, httpx.HTTPError):
            raise StorageUnavailable from None
        raise StorageUnavailable

    async def delete(self, tenant: UUID, document: UUID) -> None:
        try:
            async with (
                asyncio.timeout(3),
                httpx.AsyncClient(timeout=2, follow_redirects=False, trust_env=False) as client,
            ):
                status, _ = await self._request(client, "DELETE", tenant, document)
                if status == 204:
                    return
        except (TimeoutError, httpx.HTTPError):
            raise StorageUnavailable from None
        raise StorageUnavailable
