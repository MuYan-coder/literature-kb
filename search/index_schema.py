from __future__ import annotations


DEFAULT_EMBEDDING_DIM = 384


def text_with_keyword() -> dict[str, object]:
    return {
        "type": "text",
        "fields": {
            "keyword": {
                "type": "keyword",
                "ignore_above": 256,
            }
        },
    }


def build_chunk_index_mapping(embedding_dim: int = DEFAULT_EMBEDDING_DIM) -> dict[str, object]:
    if embedding_dim <= 0:
        raise ValueError("embedding_dim must be positive")

    return {
        "settings": {
            "index": {
                "knn": True,
            }
        },
        "mappings": {
            "dynamic": "strict",
            "properties": {
                "chunk_id": {"type": "keyword"},
                "paper_id": {"type": "keyword"},
                "source_paper_id": {"type": "keyword"},
                "title": text_with_keyword(),
                "abstract": {"type": "text"},
                "authors": text_with_keyword(),
                "year": {"type": "integer"},
                "venue": text_with_keyword(),
                "doi": {"type": "keyword"},
                "url": {"type": "keyword"},
                "keywords": text_with_keyword(),
                "pdf_path": {"type": "keyword"},
                "section_id": {"type": "keyword"},
                "paragraph_id": {"type": "keyword"},
                "section_title": text_with_keyword(),
                "section_type": {"type": "keyword"},
                "chunk_order": {"type": "integer"},
                "chunk_type": {"type": "keyword"},
                "char_count": {"type": "integer"},
                "page_start": {"type": "integer"},
                "page_end": {"type": "integer"},
                "coordinates": {"type": "keyword", "index": False},
                "prev_chunk_id": {"type": "keyword"},
                "next_chunk_id": {"type": "keyword"},
                "source_element": {"type": "keyword"},
                "created_at": {"type": "date", "ignore_malformed": True},
                "text": {"type": "text"},
                "text_embedding": {
                    "type": "knn_vector",
                    "dimension": embedding_dim,
                },
            },
        },
    }


CHUNK_INDEX_MAPPING = build_chunk_index_mapping()
