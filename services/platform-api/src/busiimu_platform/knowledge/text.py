"""Validate and index bounded UTF-8 plain text with stable line references."""

import unicodedata
from dataclasses import dataclass
from hashlib import sha256
from typing import Annotated

from pydantic import Field, field_validator

from busiimu_platform.tenant_http import TenantBody

MAX_BYTES = 8192
MAX_LINES = 400
MAX_LINE_LENGTH = 2400


@dataclass(frozen=True)
class Chunk:
    first_line: int
    line_count: int
    body: str


class Upload(TenantBody):
    filename: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,115}\.txt$")]
    text: Annotated[str, Field(min_length=1, max_length=MAX_BYTES)]

    @field_validator("text")
    @classmethod
    def validate_plain_text(cls, value: str) -> str:
        if len(value.encode("utf-8")) > MAX_BYTES or not value.lstrip("\ufeff").strip():
            raise ValueError("Supply 1–8192 bytes of nonblank UTF-8 text")
        if any(unicodedata.category(char) == "Cc" and char not in "\r\n\t" for char in value):
            raise ValueError("Text contains an unsupported control character")
        lines = cls.lines(value)
        if len(lines) > MAX_LINES or any(len(line) > MAX_LINE_LENGTH for line in lines):
            raise ValueError("Plain text exceeds line limits")
        return value

    @staticmethod
    def lines(value: str) -> list[str]:
        return value.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    @property
    def fingerprint(self) -> str:
        return sha256(self.model_dump_json().encode()).hexdigest()

    def chunks(self) -> list[Chunk]:
        chunks: list[Chunk] = []
        current: list[str] = []
        start = 1
        length = 0

        def flush() -> None:
            body = "\n".join(current)
            if body.strip():
                chunks.append(Chunk(start, len(current), body))

        for number, line in enumerate(self.lines(self.text), start=1):
            if len(current) == 20 or length + len(line) + bool(current) > MAX_LINE_LENGTH:
                flush()
                current = []
                start = number
                length = 0
            length += len(line) + bool(current)
            current.append(line)
        flush()
        return chunks
