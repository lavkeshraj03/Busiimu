"""Bounds and stable source offsets for the document ingestion pipeline."""

import pytest
from pydantic import ValidationError

from busiimu_platform.knowledge.text import Upload


def test_chunk_line_offsets_survive_blank_lines_and_crlf():
    upload = Upload(filename="report.txt", text="\r\n".join([""] * 20 + ["Evidence.", "Next."]))
    (chunk,) = upload.chunks()
    assert (chunk.first_line, chunk.line_count, chunk.body) == (21, 2, "Evidence.\nNext.")


@pytest.mark.parametrize("body", ["  ", "bad\x00text", "x" * 2401, "a\n" * 400, "💡" * 2049])
def test_upload_rejects_invalid_or_oversized_text(body):
    with pytest.raises(ValidationError):
        Upload(filename="document.txt", text=body)
