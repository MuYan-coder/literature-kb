from __future__ import annotations

from typing import Any


RESULT_FIELDS = (
    "chunk_id",
    "paper_id",
    "source_paper_id",
    "title",
    "authors",
    "year",
    "venue",
    "section_title",
    "section_type",
    "chunk_type",
    "page_start",
    "page_end",
    "text",
    "score",
    "doi",
    "url",
    "pdf_path",
)

SOURCE_FIELDS = tuple(field for field in RESULT_FIELDS if field != "score")


def format_search_response(response: dict[str, Any], query: str, mode: str) -> dict[str, Any]:
    hits_block = response.get("hits", {})
    hits = hits_block.get("hits", [])
    return {
        "query": query,
        "mode": mode,
        "total": extract_total(hits_block.get("total", len(hits))),
        "results": [format_hit(hit) for hit in hits],
    }


def format_hit(hit: dict[str, Any]) -> dict[str, Any]:
    source = hit.get("_source") or {}
    result: dict[str, Any] = {}
    for field in RESULT_FIELDS:
        if field == "score":
            result[field] = hit.get("_score")
        else:
            result[field] = source.get(field)
    return result


def extract_total(total) -> int:
    if isinstance(total, dict):
        return int(total.get("value", 0) or 0)
    return int(total or 0)
