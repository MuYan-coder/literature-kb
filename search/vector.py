from __future__ import annotations

from typing import Any, Sequence

from core.config import Settings, get_settings
from embeddings.local_embedder import SentenceTransformerEmbedder
from search.formatter import SOURCE_FIELDS, format_search_response
from search.keyword import SearchFilters, build_filter_clauses
from search.opensearch_client import create_opensearch_client


VECTOR_FIELD = "text_embedding"


def build_vector_query(query_vector: Sequence[float], top_k: int = 10, filters: SearchFilters | None = None) -> dict[str, Any]:
    if top_k <= 0:
        raise ValueError("top_k must be positive")
    vector = [float(value) for value in query_vector]
    if not vector:
        raise ValueError("query_vector must not be empty")

    knn_body: dict[str, Any] = {
        "vector": vector,
        "k": top_k,
    }
    filter_clauses = build_filter_clauses(filters or SearchFilters())
    if filter_clauses:
        knn_body["filter"] = {"bool": {"filter": filter_clauses}}

    return {
        "size": top_k,
        "query": {
            "knn": {
                VECTOR_FIELD: knn_body,
            }
        },
        "_source": list(SOURCE_FIELDS),
    }


class VectorSearcher:
    def __init__(self, client, index_name: str, embedder: SentenceTransformerEmbedder) -> None:
        self.client = client
        self.index_name = index_name
        self.embedder = embedder

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> "VectorSearcher":
        active_settings = settings or get_settings()
        return cls(
            client=create_opensearch_client(active_settings),
            index_name=active_settings.opensearch_index,
            embedder=SentenceTransformerEmbedder.from_settings(active_settings),
        )

    def search(self, query: str, top_k: int = 10, filters: SearchFilters | None = None) -> dict[str, Any]:
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("query must not be empty")
        query_vector = self.embedder.embed_text(cleaned_query)
        body = build_vector_query(query_vector=query_vector, top_k=top_k, filters=filters)
        response = self.client.search(index=self.index_name, body=body)
        return format_search_response(response, query=query, mode="vector")
