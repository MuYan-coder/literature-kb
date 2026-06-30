from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.schemas.search import SearchMode, SearchResponse
from search.keyword import SearchFilters


router = APIRouter(prefix="/api", tags=["search"])


def execute_search(query: str, mode: SearchMode, top_k: int, filters: SearchFilters) -> dict[str, Any]:
    from core.config import get_settings
    from embeddings.local_embedder import SentenceTransformerEmbedder
    from search.hybrid import HybridSearcher
    from search.keyword import KeywordSearcher
    from search.opensearch_client import create_opensearch_client
    from search.vector import VectorSearcher

    settings = get_settings()
    client = create_opensearch_client(settings)
    vector_client = None
    try:
        if mode == "keyword":
            searcher = KeywordSearcher(client, settings.opensearch_index)
        elif mode == "vector":
            searcher = VectorSearcher(
                client=client,
                index_name=settings.opensearch_index,
                embedder=SentenceTransformerEmbedder.from_settings(settings),
            )
        elif mode == "hybrid":
            vector_client = create_opensearch_client(settings)
            searcher = HybridSearcher(
                keyword_searcher=KeywordSearcher(client, settings.opensearch_index),
                vector_searcher=VectorSearcher(
                    client=vector_client,
                    index_name=settings.opensearch_index,
                    embedder=SentenceTransformerEmbedder.from_settings(settings),
                ),
            )
        else:
            raise ValueError(f"unsupported search mode: {mode}")

        return searcher.search(query=query, top_k=top_k, filters=filters)
    finally:
        if hasattr(client, "close"):
            client.close()
        if vector_client is not None and hasattr(vector_client, "close"):
            vector_client.close()


@router.get("/search", response_model=SearchResponse)
def search(
    query: str = Query(..., alias="q", min_length=1),
    mode: SearchMode = Query("hybrid"),
    top_k: int = Query(10, ge=1, le=100),
    year_from: int | None = None,
    year_to: int | None = None,
    venue: str | None = None,
    section_type: str | None = None,
    chunk_type: str | None = None,
    paper_id: str | None = None,
    source_paper_id: str | None = None,
) -> SearchResponse:
    filters = SearchFilters(
        year_from=year_from,
        year_to=year_to,
        venue=venue,
        section_type=section_type,
        chunk_type=chunk_type,
        paper_id=paper_id,
        source_paper_id=source_paper_id,
    )
    try:
        result = execute_search(query=query, mode=mode, top_k=top_k, filters=filters)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"search failed: {exc.__class__.__name__}: {exc}") from exc
    return SearchResponse(**result)
