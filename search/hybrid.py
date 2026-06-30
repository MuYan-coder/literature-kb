from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any

from core.config import Settings, get_settings
from embeddings.local_embedder import SentenceTransformerEmbedder
from search.keyword import KeywordSearcher, SearchFilters
from search.opensearch_client import create_opensearch_client
from search.vector import VectorSearcher


DEFAULT_RRF_K = 60


class HybridSearchError(RuntimeError):
    pass


class HybridSearcher:
    def __init__(self, keyword_searcher, vector_searcher, rrf_k: int = DEFAULT_RRF_K) -> None:
        self.keyword_searcher = keyword_searcher
        self.vector_searcher = vector_searcher
        self.rrf_k = rrf_k

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> "HybridSearcher":
        active_settings = settings or get_settings()
        keyword_client = create_opensearch_client(active_settings)
        vector_client = create_opensearch_client(active_settings)
        return cls(
            keyword_searcher=KeywordSearcher(keyword_client, active_settings.opensearch_index),
            vector_searcher=VectorSearcher(
                client=vector_client,
                index_name=active_settings.opensearch_index,
                embedder=SentenceTransformerEmbedder.from_settings(active_settings),
            ),
        )

    def search(self, query: str, top_k: int = 10, filters: SearchFilters | None = None) -> dict[str, Any]:
        keyword_result: dict[str, Any] | None = None
        vector_result: dict[str, Any] | None = None
        errors: list[str] = []

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = {
                "keyword": executor.submit(self.keyword_searcher.search, query, top_k, filters),
                "vector": executor.submit(self.vector_searcher.search, query, top_k, filters),
            }
            for mode, future in futures.items():
                try:
                    result = future.result()
                except Exception as exc:
                    errors.append(f"{mode}: {exc.__class__.__name__}: {exc}")
                else:
                    if mode == "keyword":
                        keyword_result = result
                    else:
                        vector_result = result

        if keyword_result is None and vector_result is None:
            raise HybridSearchError("keyword and vector searches both failed: " + "; ".join(errors))

        return fuse_ranked_results(
            query=query,
            keyword_result=keyword_result,
            vector_result=vector_result,
            top_k=top_k,
            rrf_k=self.rrf_k,
            errors=errors,
        )


def fuse_ranked_results(
    query: str,
    keyword_result: dict[str, Any] | None,
    vector_result: dict[str, Any] | None,
    top_k: int = 10,
    rrf_k: int = DEFAULT_RRF_K,
    errors: list[str] | None = None,
) -> dict[str, Any]:
    if top_k <= 0:
        raise ValueError("top_k must be positive")
    if rrf_k <= 0:
        raise ValueError("rrf_k must be positive")

    scored: dict[str, dict[str, Any]] = {}
    rrf_scores: dict[str, float] = {}
    insertion_order: dict[str, int] = {}
    next_order = 0

    for result in (keyword_result, vector_result):
        if not result:
            continue
        for rank, item in enumerate(result.get("results", []), start=1):
            chunk_id = item.get("chunk_id")
            if not chunk_id:
                continue
            if chunk_id not in scored:
                scored[chunk_id] = dict(item)
                insertion_order[chunk_id] = next_order
                next_order += 1
            rrf_scores[chunk_id] = rrf_scores.get(chunk_id, 0.0) + reciprocal_rank_score(rank, rrf_k)
            scored[chunk_id]["score"] = rrf_scores[chunk_id]

    ordered = sorted(
        scored.values(),
        key=lambda item: (-float(item.get("score") or 0.0), insertion_order[str(item.get("chunk_id"))]),
    )
    fused = ordered[:top_k]
    active_errors = errors or []
    return {
        "query": query,
        "mode": "hybrid",
        "total": len(ordered),
        "results": fused,
        "degraded": bool(active_errors),
        "errors": active_errors,
    }


def reciprocal_rank_score(rank: int, rrf_k: int = DEFAULT_RRF_K) -> float:
    return 1.0 / (rrf_k + rank)

