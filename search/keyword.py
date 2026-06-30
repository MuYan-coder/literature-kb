from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.config import Settings, get_settings
from search.formatter import SOURCE_FIELDS, format_search_response
from search.opensearch_client import create_opensearch_client


WEIGHTED_BM25_FIELDS = ["title^4", "keywords^3", "abstract^2", "text"]


@dataclass(frozen=True)
class SearchFilters:
    year_from: int | None = None
    year_to: int | None = None
    venue: str | None = None
    section_type: str | None = None
    chunk_type: str | None = None
    paper_id: str | None = None
    source_paper_id: str | None = None

    def has_filters(self) -> bool:
        return any(value is not None and value != "" for value in self.__dict__.values())


def build_keyword_query(query: str, top_k: int = 10, filters: SearchFilters | None = None) -> dict[str, Any]:
    cleaned_query = query.strip()
    if not cleaned_query:
        raise ValueError("query must not be empty")
    if top_k <= 0:
        raise ValueError("top_k must be positive")

    bool_query: dict[str, Any] = {
        "must": [
            {
                "multi_match": {
                    "query": cleaned_query,
                    "fields": WEIGHTED_BM25_FIELDS,
                    "type": "best_fields",
                }
            }
        ]
    }
    filter_clauses = build_filter_clauses(filters or SearchFilters())
    if filter_clauses:
        bool_query["filter"] = filter_clauses

    return {
        "size": top_k,
        "query": {"bool": bool_query},
        "_source": list(SOURCE_FIELDS),
    }


def build_filter_clauses(filters: SearchFilters) -> list[dict[str, Any]]:
    clauses: list[dict[str, Any]] = []
    year_range: dict[str, int] = {}
    if filters.year_from is not None:
        year_range["gte"] = filters.year_from
    if filters.year_to is not None:
        year_range["lte"] = filters.year_to
    if year_range:
        clauses.append({"range": {"year": year_range}})

    term_fields = {
        "venue.keyword": filters.venue,
        "section_type": filters.section_type,
        "chunk_type": filters.chunk_type,
        "paper_id": filters.paper_id,
        "source_paper_id": filters.source_paper_id,
    }
    for field, value in term_fields.items():
        if value is not None and str(value).strip():
            clauses.append({"term": {field: str(value).strip()}})
    return clauses


class KeywordSearcher:
    def __init__(self, client, index_name: str) -> None:
        self.client = client
        self.index_name = index_name

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> "KeywordSearcher":
        active_settings = settings or get_settings()
        return cls(create_opensearch_client(active_settings), active_settings.opensearch_index)

    def search(self, query: str, top_k: int = 10, filters: SearchFilters | None = None) -> dict[str, Any]:
        body = build_keyword_query(query=query, top_k=top_k, filters=filters)
        response = self.client.search(index=self.index_name, body=body)
        return format_search_response(response, query=query, mode="keyword")
