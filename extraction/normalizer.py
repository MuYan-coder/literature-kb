from __future__ import annotations

import hashlib
import re
import string
from typing import Iterable


COMMON_SINGLE_WORD_MENTIONS = {
    "method",
    "result",
    "paper",
    "study",
    "approach",
    "experiment",
}

_EDGE_PUNCTUATION = string.punctuation + "，。！？；：、“”‘’（）【】《》"


def normalize_entity_name(value: str | None) -> str:
    if not value:
        return ""
    text = str(value).strip()
    text = text.strip(_EDGE_PUNCTUATION)
    text = re.sub(r"[-‐‑‒–—]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.casefold().strip()


def is_valid_entity_mention(value: str | None) -> bool:
    normalized = normalize_entity_name(value)
    if len(normalized) < 2:
        return False
    if normalized.isdigit():
        return False
    if normalized in COMMON_SINGLE_WORD_MENTIONS:
        return False
    return True


def find_evidence_span(text: str | None, evidence_text: str | None) -> tuple[int, int] | None:
    if not text or not evidence_text:
        return None
    start = text.find(evidence_text)
    if start < 0:
        return None
    return start, start + len(evidence_text)


def normalize_for_hash(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", str(value).casefold()).strip()


def stable_hash(*parts: object) -> str:
    normalized_parts = [normalize_for_hash("" if part is None else str(part)) for part in parts]
    payload = "\x1f".join(normalized_parts)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def stable_id(prefix: str, *parts: object, length: int = 40) -> str:
    safe_prefix = re.sub(r"[^A-Za-z0-9_]+", "_", prefix).strip("_") or "id"
    digest = stable_hash(*parts)[:length]
    value = f"{safe_prefix}_{digest}"
    if len(value) > 64:
        digest_length = max(1, 63 - len(safe_prefix))
        value = f"{safe_prefix}_{digest[:digest_length]}"
    return value


def deduplicate_mentions(candidates: Iterable[object]) -> list[object]:
    seen: set[tuple[object, object, object, object]] = set()
    unique: list[object] = []
    for candidate in candidates:
        key = (
            getattr(candidate, "normalized_name", None),
            getattr(candidate, "entity_type", None),
            getattr(candidate, "start_char", None),
            getattr(candidate, "end_char", None),
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(candidate)
    return unique
