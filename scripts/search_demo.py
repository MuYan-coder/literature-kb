from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.config import get_settings
from embeddings.local_embedder import SentenceTransformerEmbedder
from search.hybrid import HybridSearcher
from search.keyword import KeywordSearcher, SearchFilters
from search.opensearch_client import create_opensearch_client
from search.vector import VectorSearcher


def dump_json_for_cli(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=True, indent=2, default=str)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Search indexed literature chunks.")
    parser.add_argument("--query", required=True, help="Search query text.")
    parser.add_argument("--mode", default="hybrid", choices=["keyword", "vector", "hybrid"], help="Search mode.")
    parser.add_argument("--top-k", type=int, default=5, help="Number of results to return.")
    parser.add_argument("--year-from", type=int, default=None)
    parser.add_argument("--year-to", type=int, default=None)
    parser.add_argument("--venue", default=None)
    parser.add_argument("--section-type", default=None)
    parser.add_argument("--chunk-type", default=None)
    parser.add_argument("--paper-id", default=None)
    parser.add_argument("--source-paper-id", default=None)
    args = parser.parse_args(argv)

    filters = SearchFilters(
        year_from=args.year_from,
        year_to=args.year_to,
        venue=args.venue,
        section_type=args.section_type,
        chunk_type=args.chunk_type,
        paper_id=args.paper_id,
        source_paper_id=args.source_paper_id,
    )
    settings = get_settings()
    client = create_opensearch_client(settings)
    vector_client = None
    try:
        if args.mode == "keyword":
            searcher = KeywordSearcher(client, settings.opensearch_index)
        elif args.mode == "vector":
            searcher = VectorSearcher(
                client=client,
                index_name=settings.opensearch_index,
                embedder=SentenceTransformerEmbedder.from_settings(settings),
            )
        else:
            vector_client = create_opensearch_client(settings)
            searcher = HybridSearcher(
                keyword_searcher=KeywordSearcher(client, settings.opensearch_index),
                vector_searcher=VectorSearcher(
                    client=vector_client,
                    index_name=settings.opensearch_index,
                    embedder=SentenceTransformerEmbedder.from_settings(settings),
                ),
            )
        result = searcher.search(query=args.query, top_k=args.top_k, filters=filters)
    except Exception as exc:
        print(dump_json_for_cli({"status": "failed", "error_type": exc.__class__.__name__, "error_message": str(exc)}), file=sys.stderr)
        return 1
    finally:
        if hasattr(client, "close"):
            client.close()
        if vector_client is not None and hasattr(vector_client, "close"):
            vector_client.close()

    print(dump_json_for_cli(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
