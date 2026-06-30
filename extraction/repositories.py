from __future__ import annotations

from datetime import datetime
import json
from typing import Any, Mapping

from sqlalchemy import text

from db.models import validate_table_prefix
from extraction.models import (
    EntityMentionCandidate,
    EntityRecord,
    ExtractionChunkRecord,
    KnowledgeUnitCandidate,
    UnitEntityLinkCandidate,
)
from extraction.normalizer import stable_id


def read_extraction_chunks(
    connection,
    table_prefix: str,
    stage: str,
    allowed_chunk_types: tuple[str, ...] | list[str] = ("abstract", "body"),
    paper_id: str | None = None,
    limit: int | None = None,
    reprocess: bool = False,
) -> list[ExtractionChunkRecord]:
    chunks_table = prefixed_table(table_prefix, "chunks")
    papers_table = prefixed_table(table_prefix, "papers")
    jobs_table = prefixed_table(table_prefix, "extraction_jobs")

    params: dict[str, Any] = {"stage": stage}
    chunk_type_placeholders: list[str] = []
    for index, chunk_type in enumerate(allowed_chunk_types):
        key = f"chunk_type_{index}"
        params[key] = chunk_type
        chunk_type_placeholders.append(f":{key}")

    where_clauses = ["1=1"]
    if chunk_type_placeholders:
        where_clauses.append(f"c.chunk_type IN ({', '.join(chunk_type_placeholders)})")
    if paper_id is not None:
        where_clauses.append("c.paper_id = :paper_id")
        params["paper_id"] = paper_id
    if not reprocess:
        where_clauses.append(
            f"""NOT EXISTS (
    SELECT 1
    FROM {jobs_table} j
    WHERE j.stage = :stage
      AND j.chunk_id = c.chunk_id
      AND j.status = 'success'
)"""
        )

    sql = f"""
SELECT
    c.chunk_id,
    c.paper_id,
    c.source_paper_id,
    p.title,
    p.year,
    c.chunk_type,
    c.section_title,
    c.section_type,
    c.text,
    c.page_start,
    c.page_end,
    c.chunk_order
FROM {chunks_table} c
JOIN {papers_table} p ON p.paper_id = c.paper_id
WHERE {' AND '.join(where_clauses)}
ORDER BY c.paper_id, c.chunk_order
""".strip()
    if limit is not None:
        sql += "\nLIMIT :limit"
        params["limit"] = int(limit)

    rows = connection.execute(text(sql), params).mappings().all()
    return [_chunk_from_mapping(row) for row in rows]


def upsert_entity(connection, table_prefix: str, entity: EntityRecord) -> None:
    table_name = prefixed_table(table_prefix, "entities")
    now = datetime.now()
    connection.execute(
        text(
            f"""
INSERT INTO {table_name} (
    entity_id,
    canonical_name,
    normalized_name,
    entity_type,
    aliases,
    definition,
    first_seen_year,
    frequency,
    source,
    confidence,
    review_status,
    created_at,
    updated_at
) VALUES (
    :entity_id,
    :canonical_name,
    :normalized_name,
    :entity_type,
    :aliases,
    :definition,
    :first_seen_year,
    1,
    :source,
    :confidence,
    :review_status,
    :created_at,
    :updated_at
)
ON DUPLICATE KEY UPDATE
    canonical_name = VALUES(canonical_name),
    aliases = VALUES(aliases),
    definition = VALUES(definition),
    first_seen_year = COALESCE(first_seen_year, VALUES(first_seen_year)),
    frequency = frequency + 1,
    confidence = VALUES(confidence),
    updated_at = VALUES(updated_at)
""".strip()
        ),
        {
            "entity_id": entity.entity_id,
            "canonical_name": entity.canonical_name,
            "normalized_name": entity.normalized_name,
            "entity_type": entity.entity_type,
            "aliases": entity.aliases,
            "definition": entity.definition,
            "first_seen_year": entity.first_seen_year,
            "source": entity.source,
            "confidence": entity.confidence,
            "review_status": entity.review_status,
            "created_at": now,
            "updated_at": now,
        },
    )


def insert_entity_mention(
    connection,
    table_prefix: str,
    mention_id: str,
    entity_id: str,
    chunk: ExtractionChunkRecord,
    mention: EntityMentionCandidate,
    extractor: str = "gliner",
) -> None:
    table_name = prefixed_table(table_prefix, "entity_mentions")
    connection.execute(
        text(
            f"""
INSERT IGNORE INTO {table_name} (
    mention_id,
    entity_id,
    paper_id,
    source_paper_id,
    chunk_id,
    mention_text,
    normalized_mention,
    entity_type,
    section_title,
    section_type,
    page_start,
    page_end,
    start_char,
    end_char,
    confidence,
    extractor,
    created_at
) VALUES (
    :mention_id,
    :entity_id,
    :paper_id,
    :source_paper_id,
    :chunk_id,
    :mention_text,
    :normalized_mention,
    :entity_type,
    :section_title,
    :section_type,
    :page_start,
    :page_end,
    :start_char,
    :end_char,
    :confidence,
    :extractor,
    :created_at
)
""".strip()
        ),
        {
            "mention_id": mention_id,
            "entity_id": entity_id,
            "paper_id": chunk.paper_id,
            "source_paper_id": chunk.source_paper_id,
            "chunk_id": chunk.chunk_id,
            "mention_text": mention.mention_text,
            "normalized_mention": mention.normalized_name,
            "entity_type": mention.entity_type,
            "section_title": chunk.section_title,
            "section_type": chunk.section_type,
            "page_start": chunk.page_start,
            "page_end": chunk.page_end,
            "start_char": mention.start_char,
            "end_char": mention.end_char,
            "confidence": mention.confidence,
            "extractor": extractor,
            "created_at": datetime.now(),
        },
    )


def read_entity_mentions_for_chunk(connection, table_prefix: str, chunk_id: str) -> list[dict[str, Any]]:
    table_name = prefixed_table(table_prefix, "entity_mentions")
    rows = connection.execute(
        text(
            f"""
SELECT
    mention_id,
    entity_id,
    paper_id,
    source_paper_id,
    chunk_id,
    mention_text,
    normalized_mention,
    entity_type,
    section_title,
    section_type,
    page_start,
    page_end,
    start_char,
    end_char,
    confidence,
    extractor
FROM {table_name}
WHERE chunk_id = :chunk_id
ORDER BY start_char, end_char, mention_id
""".strip()
        ),
        {"chunk_id": chunk_id},
    ).mappings().all()
    return [dict(row) for row in rows]


def upsert_knowledge_unit(
    connection,
    table_prefix: str,
    chunk: ExtractionChunkRecord,
    unit: KnowledgeUnitCandidate,
) -> None:
    table_name = prefixed_table(table_prefix, "knowledge_units")
    connection.execute(
        text(
            f"""
INSERT INTO {table_name} (
    unit_id,
    unit_hash,
    paper_id,
    source_paper_id,
    chunk_id,
    unit_type,
    content,
    evidence_text,
    evidence_start_char,
    evidence_end_char,
    section_title,
    section_type,
    claim_scope,
    related_entity_mentions,
    confidence,
    extractor,
    review_status,
    created_at
) VALUES (
    :unit_id,
    :unit_hash,
    :paper_id,
    :source_paper_id,
    :chunk_id,
    :unit_type,
    :content,
    :evidence_text,
    :evidence_start_char,
    :evidence_end_char,
    :section_title,
    :section_type,
    :claim_scope,
    :related_entity_mentions,
    :confidence,
    :extractor,
    :review_status,
    :created_at
)
ON DUPLICATE KEY UPDATE
    content = VALUES(content),
    evidence_text = VALUES(evidence_text),
    evidence_start_char = VALUES(evidence_start_char),
    evidence_end_char = VALUES(evidence_end_char),
    claim_scope = VALUES(claim_scope),
    related_entity_mentions = VALUES(related_entity_mentions),
    confidence = VALUES(confidence)
""".strip()
        ),
        {
            "unit_id": unit.unit_id,
            "unit_hash": unit.unit_hash,
            "paper_id": chunk.paper_id,
            "source_paper_id": chunk.source_paper_id,
            "chunk_id": chunk.chunk_id,
            "unit_type": unit.unit_type,
            "content": unit.content,
            "evidence_text": unit.evidence_text,
            "evidence_start_char": unit.evidence_start_char,
            "evidence_end_char": unit.evidence_end_char,
            "section_title": chunk.section_title,
            "section_type": chunk.section_type,
            "claim_scope": unit.claim_scope,
            "related_entity_mentions": json.dumps(unit.related_entity_mentions, ensure_ascii=False),
            "confidence": unit.confidence,
            "extractor": unit.extractor,
            "review_status": unit.review_status,
            "created_at": datetime.now(),
        },
    )


def insert_unit_entity_link(connection, table_prefix: str, link: UnitEntityLinkCandidate) -> None:
    table_name = prefixed_table(table_prefix, "knowledge_unit_entities")
    connection.execute(
        text(
            f"""
INSERT IGNORE INTO {table_name} (
    unit_id,
    entity_id,
    role,
    match_source,
    confidence,
    created_at
) VALUES (
    :unit_id,
    :entity_id,
    :role,
    :match_source,
    :confidence,
    :created_at
)
""".strip()
        ),
        {
            "unit_id": link.unit_id,
            "entity_id": link.entity_id,
            "role": link.role,
            "match_source": link.match_source,
            "confidence": link.confidence,
            "created_at": datetime.now(),
        },
    )


def write_extraction_job(
    connection,
    table_prefix: str,
    stage: str,
    chunk_id: str,
    paper_id: str,
    status: str,
    processed_count: int = 0,
    error_message: str | None = None,
    started_at: datetime | None = None,
    finished_at: datetime | None = None,
) -> None:
    table_name = prefixed_table(table_prefix, "extraction_jobs")
    now = datetime.now()
    connection.execute(
        text(
            f"""
INSERT INTO {table_name} (
    job_id,
    stage,
    chunk_id,
    paper_id,
    status,
    processed_count,
    error_message,
    started_at,
    finished_at
) VALUES (
    :job_id,
    :stage,
    :chunk_id,
    :paper_id,
    :status,
    :processed_count,
    :error_message,
    :started_at,
    :finished_at
)
ON DUPLICATE KEY UPDATE
    status = VALUES(status),
    processed_count = VALUES(processed_count),
    error_message = VALUES(error_message),
    started_at = VALUES(started_at),
    finished_at = VALUES(finished_at)
""".strip()
        ),
        {
            "job_id": stable_id("job", stage, chunk_id),
            "stage": stage,
            "chunk_id": chunk_id,
            "paper_id": paper_id,
            "status": status,
            "processed_count": processed_count,
            "error_message": error_message,
            "started_at": started_at or now,
            "finished_at": finished_at or now,
        },
    )


def prefixed_table(table_prefix: str, suffix: str) -> str:
    validate_table_prefix(table_prefix)
    return f"{table_prefix}{suffix}"


def _chunk_from_mapping(row: Mapping[str, Any]) -> ExtractionChunkRecord:
    return ExtractionChunkRecord(
        chunk_id=str(row["chunk_id"]),
        paper_id=str(row["paper_id"]),
        source_paper_id=str(row["source_paper_id"]),
        title=str(row.get("title") or ""),
        year=_optional_int(row.get("year")),
        chunk_type=str(row["chunk_type"]),
        section_title=_optional_str(row.get("section_title")),
        section_type=_optional_str(row.get("section_type")),
        text=str(row["text"]),
        page_start=_optional_int(row.get("page_start")),
        page_end=_optional_int(row.get("page_end")),
        chunk_order=_optional_int(row.get("chunk_order")),
    )


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text_value = str(value)
    return text_value if text_value else None


def _optional_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    return int(value)
