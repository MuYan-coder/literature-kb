from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
import hashlib
from typing import Any, Iterable

from sqlalchemy import text
from sqlalchemy.engine import Engine

from core.config import Settings, get_settings
from db.app_mysql import create_app_engine
from db.models import validate_table_prefix
from embeddings.local_embedder import SentenceTransformerEmbedder
from search.indexer import OpenSearchChunkIndexer, build_chunk_document, build_embedding_input
from search.opensearch_client import create_opensearch_client


INDEXED_CHUNK_TYPES = ("abstract", "body", "figure_caption", "table_caption")


@dataclass(frozen=True)
class ChunkIndexRecord:
    chunk_id: str
    paper_id: str
    source_paper_id: str
    title: str | None
    abstract: str | None
    authors: str | None
    year: int | None
    venue: str | None
    doi: str | None
    url: str | None
    keywords: str | None
    pdf_path: str | None
    section_id: str | None
    paragraph_id: str | None
    chunk_order: int
    chunk_type: str
    section_title: str | None
    section_type: str | None
    text: str
    char_count: int | None
    page_start: int | None
    page_end: int | None
    coordinates: str | None
    prev_chunk_id: str | None
    next_chunk_id: str | None
    source_element: str | None
    created_at: Any | None

    @classmethod
    def from_mapping(cls, row) -> "ChunkIndexRecord":
        data = dict(row)
        return cls(**{field: data.get(field) for field in cls.__dataclass_fields__})


@dataclass(frozen=True)
class SyncOpenSearchResult:
    index_name: str
    total_chunks: int
    succeeded: int
    failed: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SyncOpenSearchError(RuntimeError):
    pass


def sync_chunks_to_opensearch(
    limit: int = 100,
    reindex: bool = False,
    settings: Settings | None = None,
    app_engine: Engine | None = None,
    opensearch_client=None,
    embedder: SentenceTransformerEmbedder | None = None,
    index_name: str | None = None,
) -> SyncOpenSearchResult:
    if limit <= 0:
        raise ValueError("limit must be positive")

    active_settings = settings or get_settings()
    target_index = index_name or active_settings.opensearch_index
    engine = app_engine or create_app_engine(active_settings)
    client = opensearch_client or create_opensearch_client(active_settings)
    active_embedder = embedder or SentenceTransformerEmbedder.from_settings(active_settings)
    owns_engine = app_engine is None
    owns_client = opensearch_client is None

    try:
        with engine.begin() as connection:
            records = read_pending_chunk_records(
                connection=connection,
                table_prefix=active_settings.app_table_prefix,
                index_name=target_index,
                limit=limit,
                reindex=reindex,
            )
            indexer = OpenSearchChunkIndexer(client, target_index)
            return sync_chunk_records(
                records=records,
                embedder=active_embedder,
                indexer=indexer,
                connection=connection,
                table_prefix=active_settings.app_table_prefix,
                index_name=target_index,
            )
    finally:
        if owns_client and hasattr(client, "close"):
            client.close()
        if owns_engine:
            engine.dispose()


def read_pending_chunk_records(
    connection,
    table_prefix: str,
    index_name: str,
    limit: int,
    reindex: bool = False,
) -> list[ChunkIndexRecord]:
    validate_table_prefix(table_prefix)
    if limit <= 0:
        return []

    chunks_table = prefixed_table(table_prefix, "chunks")
    papers_table = prefixed_table(table_prefix, "papers")
    jobs_table = prefixed_table(table_prefix, "index_jobs")
    skip_success_clause = "" if reindex else "AND j.chunk_id IS NULL"
    chunk_type_clause = ", ".join(f"'{chunk_type}'" for chunk_type in INDEXED_CHUNK_TYPES)
    statement = text(
        f"""
SELECT
    c.chunk_id,
    c.paper_id,
    c.source_paper_id,
    p.title,
    p.abstract,
    p.authors,
    p.year,
    p.venue,
    p.doi,
    p.url,
    p.keywords,
    p.pdf_path,
    c.section_id,
    c.paragraph_id,
    c.chunk_order,
    c.chunk_type,
    c.section_title,
    c.section_type,
    c.text,
    c.char_count,
    c.page_start,
    c.page_end,
    c.coordinates,
    c.prev_chunk_id,
    c.next_chunk_id,
    c.source_element,
    c.created_at
FROM {chunks_table} c
JOIN {papers_table} p ON p.paper_id = c.paper_id
LEFT JOIN {jobs_table} j
    ON j.chunk_id = c.chunk_id
    AND j.index_name = :index_name
    AND j.status = 'success'
WHERE c.chunk_type IN ({chunk_type_clause})
{skip_success_clause}
ORDER BY c.paper_id, c.chunk_order
LIMIT :limit
""".strip()
    )
    rows = connection.execute(statement, {"index_name": index_name, "limit": limit}).mappings().all()
    return [ChunkIndexRecord.from_mapping(row) for row in rows]


def sync_chunk_records(
    records: Iterable[ChunkIndexRecord],
    embedder,
    indexer: OpenSearchChunkIndexer,
    connection,
    table_prefix: str,
    index_name: str,
) -> SyncOpenSearchResult:
    record_list = list(records)
    if not record_list:
        return SyncOpenSearchResult(index_name=index_name, total_chunks=0, succeeded=0, failed=0)

    inputs = [build_embedding_input(record.title, record.section_title, record.text) for record in record_list]
    try:
        embeddings = embedder.embed_texts(inputs)
        if len(embeddings) != len(record_list):
            raise SyncOpenSearchError(f"embedding count mismatch: expected {len(record_list)}, got {len(embeddings)}")
    except Exception as exc:
        for record in record_list:
            write_index_job(connection, table_prefix, record.chunk_id, index_name, "failed", str(exc))
        return SyncOpenSearchResult(index_name=index_name, total_chunks=len(record_list), succeeded=0, failed=len(record_list))

    succeeded = 0
    failed = 0
    for record, embedding in zip(record_list, embeddings):
        try:
            document = build_chunk_document(record, embedding)
            indexer.index_document(document)
            write_index_job(connection, table_prefix, record.chunk_id, index_name, "success")
            succeeded += 1
        except Exception as exc:
            write_index_job(connection, table_prefix, record.chunk_id, index_name, "failed", str(exc))
            failed += 1

    return SyncOpenSearchResult(index_name=index_name, total_chunks=len(record_list), succeeded=succeeded, failed=failed)


def write_index_job(
    connection,
    table_prefix: str,
    chunk_id: str,
    index_name: str,
    status: str,
    error_message: str | None = None,
    indexed_at: datetime | None = None,
) -> None:
    table_name = prefixed_table(table_prefix, "index_jobs")
    now = indexed_at or datetime.now()
    params = {
        "job_id": build_index_job_id(index_name, chunk_id),
        "chunk_id": chunk_id,
        "index_name": index_name,
        "status": status,
        "error_message": truncate_error_message(error_message),
        "indexed_at": now if status == "success" else None,
    }
    statement = text(
        f"""
INSERT INTO {table_name} (
    job_id,
    chunk_id,
    index_name,
    status,
    error_message,
    indexed_at
) VALUES (
    :job_id,
    :chunk_id,
    :index_name,
    :status,
    :error_message,
    :indexed_at
)
ON DUPLICATE KEY UPDATE
    status = VALUES(status),
    error_message = VALUES(error_message),
    indexed_at = VALUES(indexed_at)
""".strip()
    )
    connection.execute(statement, params)


def build_index_job_id(index_name: str, chunk_id: str) -> str:
    digest = hashlib.sha1(f"{index_name}|{chunk_id}".encode("utf-8")).hexdigest()[:32]
    return f"J-{digest}"


def truncate_error_message(error_message: str | None) -> str | None:
    if error_message is None:
        return None
    return error_message[:4000]


def prefixed_table(table_prefix: str, suffix: str) -> str:
    validate_table_prefix(table_prefix)
    return f"{table_prefix}{suffix}"
