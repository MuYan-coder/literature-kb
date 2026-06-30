from __future__ import annotations

import re
from typing import Iterable


def normalize_whitespace(value: str | None) -> str:
    if not value:
        return ""
    blocks = re.split(r"\n\s*\n", str(value).strip())
    cleaned_blocks: list[str] = []
    for block in blocks:
        lines = [re.sub(r"\s+", " ", line).strip() for line in block.splitlines()]
        text = " ".join(line for line in lines if line).strip()
        if text:
            cleaned_blocks.append(text)
    return "\n\n".join(cleaned_blocks)


def join_paragraphs(values: Iterable[str]) -> str:
    cleaned = [normalize_whitespace(value) for value in values]
    return "\n\n".join(value for value in cleaned if value)


def char_count(value: str | None) -> int:
    return len(value or "")
