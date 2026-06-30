from __future__ import annotations

from datetime import date, datetime
from typing import Any, Sequence


DOCUMENT_FIELDS = (
    "chunk_id",
    "paper_id",
    "source_paper_id",
    "title",
    "abstract",
    "authors",
    "year",
    "venue",
    "doi",
    "url",
    "keywords",
    "pdf_path",
    "section_id",
    "paragraph_id",
    "section_title",
    "section_type",
    "chunk_order",
    "chunk_type",
    "char_count",
    "page_start",
    "page_end",
    "coordinates",
    "prev_chunk_id",
    "next_chunk_id",
    "source_element",
    "created_at",
    "text",
)


def build_embedding_input(title: str | None, section_title: str | None, text: str | None) -> str:
    parts = [part.strip() for part in (title, section_title, text) if part and part.strip()]
    return "\n\n".join(parts)


def build_chunk_document(record, embedding: Sequence[float]) -> dict[str, Any]:
    document = {field: serialize_value(getattr(record, field)) for field in DOCUMENT_FIELDS}
    document["text_embedding"] = [float(value) for value in embedding]
    return document


def serialize_value(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


class OpenSearchChunkIndexer:
    def __init__(self, client, index_name: str) -> None:
        self.client = client
        self.index_name = index_name

    def index_document(self, document: dict[str, Any]) -> dict[str, Any]:
        chunk_id = str(document["chunk_id"])
        return self.client.index(index=self.index_name, id=chunk_id, body=document)
