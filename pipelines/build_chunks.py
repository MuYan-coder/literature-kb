from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.schemas.parsed import ParsedDocument, ParsedFigure, ParsedParagraph, ParsedReference, ParsedSection, ParsedTable
from chunking.chunker import ChunkRecord, ChunkingConfig, EvidenceChunker
from core.config import Settings, get_settings
from db.app_mysql import create_app_engine
from db.models import validate_table_prefix
from grobid.tei_parser import GrobidTEIParser


@dataclass(frozen=True)
class BuildChunksResult:
    paper_id: str
    source_paper_id: str | None
    chunk_count: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class BuildChunksError(RuntimeError):
    pass


def build_chunks_for_paper(
    paper_id: str,
    settings: Settings | None = None,
    app_engine: Engine | None = None,
) -> BuildChunksResult:
    active_settings = settings or get_settings()
    engine = app_engine or create_app_engine(active_settings)
    owns_engine = app_engine is None
    try:
        with engine.begin() as connection:
            source_paper_id = read_source_paper_id(connection, active_settings.app_table_prefix, paper_id)
            if source_paper_id is None:
                raise BuildChunksError(f"paper_id was not found: {paper_id}")
            tei_path = latest_tei_path(connection, active_settings.app_table_prefix, paper_id, active_settings)
            doc = load_parsed_document(connection, active_settings.app_table_prefix, paper_id, tei_path=tei_path)
            chunks = EvidenceChunker(source_paper_id=source_paper_id, config=config_from_settings(active_settings)).build_chunks(doc)
            count = write_chunks(connection, active_settings.app_table_prefix, paper_id, chunks)
        return BuildChunksResult(paper_id=paper_id, source_paper_id=source_paper_id, chunk_count=count)
    finally:
        if owns_engine:
            engine.dispose()


def config_from_settings(settings: Settings) -> ChunkingConfig:
    return ChunkingConfig(
        min_chars=settings.chunk_min_chars,
        target_chars=settings.chunk_target_chars,
        max_chars=settings.chunk_max_chars,
        overlap_chars=settings.chunk_overlap_chars,
    )


def read_source_paper_id(connection, table_prefix: str, paper_id: str) -> str | None:
    table_name = prefixed_table(table_prefix, "papers")
    row = connection.execute(
        text(f"SELECT source_paper_id FROM {table_name} WHERE paper_id = :paper_id"),
        {"paper_id": paper_id},
    ).mappings().first()
    return str(row["source_paper_id"]) if row else None


def latest_tei_path(connection, table_prefix: str, paper_id: str, settings: Settings) -> str | None:
    table_name = prefixed_table(table_prefix, "parse_jobs")
    row = connection.execute(
        text(
            f"""
SELECT tei_path
FROM {table_name}
WHERE paper_id = :paper_id AND status = 'success' AND tei_path IS NOT NULL
ORDER BY finished_at DESC, started_at DESC
LIMIT 1
""".strip()
        ),
        {"paper_id": paper_id},
    ).mappings().first()
    if row and row["tei_path"]:
        return str(row["tei_path"])
    fallback = Path(settings.tei_dir) / f"{paper_id}.tei.xml"
    return str(fallback) if fallback.is_file() else None


def load_parsed_document(connection, table_prefix: str, paper_id: str, tei_path: str | None = None) -> ParsedDocument:
    paper = connection.execute(
        text(
            f"""
SELECT title, abstract
FROM {prefixed_table(table_prefix, 'papers')}
WHERE paper_id = :paper_id
""".strip()
        ),
        {"paper_id": paper_id},
    ).mappings().first()
    if paper is None:
        raise BuildChunksError(f"paper_id was not found: {paper_id}")

    title = paper["title"]
    abstract = paper["abstract"]
    if tei_path and Path(tei_path).is_file() and (not title or not abstract):
        parsed_from_tei = GrobidTEIParser().parse(paper_id, tei_path)
        title = title or parsed_from_tei.title
        abstract = abstract or parsed_from_tei.abstract

    sections = load_sections(connection, table_prefix, paper_id)
    figures = load_figures(connection, table_prefix, paper_id)
    tables = load_tables(connection, table_prefix, paper_id)
    references = load_references(connection, table_prefix, paper_id)
    return ParsedDocument(
        paper_id=paper_id,
        title=title,
        abstract=abstract,
        sections=sections,
        figures=figures,
        tables=tables,
        references=references,
        tei_path=tei_path or "",
    )


def load_sections(connection, table_prefix: str, paper_id: str) -> list[ParsedSection]:
    section_rows = connection.execute(
        text(
            f"""
SELECT section_id, section_order, section_title, section_type, page_start, page_end, coordinates
FROM {prefixed_table(table_prefix, 'sections')}
WHERE paper_id = :paper_id
ORDER BY section_order
""".strip()
        ),
        {"paper_id": paper_id},
    ).mappings().all()
    paragraph_rows = connection.execute(
        text(
            f"""
SELECT paragraph_id, section_id, paragraph_order, text, page_start, page_end, coordinates, raw_xml
FROM {prefixed_table(table_prefix, 'paragraphs')}
WHERE paper_id = :paper_id
ORDER BY paragraph_order
""".strip()
        ),
        {"paper_id": paper_id},
    ).mappings().all()
    paragraphs_by_section: dict[str | None, list[ParsedParagraph]] = {}
    for row in paragraph_rows:
        paragraphs_by_section.setdefault(row["section_id"], []).append(
            ParsedParagraph(
                paragraph_id=row["paragraph_id"],
                paragraph_order=row["paragraph_order"],
                text=row["text"],
                page_start=row["page_start"],
                page_end=row["page_end"],
                coordinates=row["coordinates"],
                raw_xml=row["raw_xml"],
            )
        )
    sections: list[ParsedSection] = []
    for row in section_rows:
        sections.append(
            ParsedSection(
                section_id=row["section_id"],
                section_order=row["section_order"],
                section_title=row["section_title"],
                section_type=row["section_type"],
                page_start=row["page_start"],
                page_end=row["page_end"],
                coordinates=row["coordinates"],
                paragraphs=paragraphs_by_section.get(row["section_id"], []),
            )
        )
    if not sections and paragraph_rows:
        sections.append(
            ParsedSection(
                section_order=1,
                section_title=None,
                section_type="unknown",
                paragraphs=paragraphs_by_section.get(None, []),
            )
        )
    return sections


def load_figures(connection, table_prefix: str, paper_id: str) -> list[ParsedFigure]:
    rows = connection.execute(
        text(
            f"""
SELECT label, caption, figure_type, page_start, page_end, coordinates, raw_xml
FROM {prefixed_table(table_prefix, 'figures')}
WHERE paper_id = :paper_id
ORDER BY figure_id
""".strip()
        ),
        {"paper_id": paper_id},
    ).mappings().all()
    return [ParsedFigure(**dict(row)) for row in rows]


def load_tables(connection, table_prefix: str, paper_id: str) -> list[ParsedTable]:
    rows = connection.execute(
        text(
            f"""
SELECT label, caption, table_text, page_start, page_end, coordinates, raw_xml
FROM {prefixed_table(table_prefix, 'tables')}
WHERE paper_id = :paper_id
ORDER BY table_id
""".strip()
        ),
        {"paper_id": paper_id},
    ).mappings().all()
    return [ParsedTable(**dict(row)) for row in rows]


def load_references(connection, table_prefix: str, paper_id: str) -> list[ParsedReference]:
    rows = connection.execute(
        text(
            f"""
SELECT ref_order, title, authors, venue, year, doi, raw_citation, raw_xml
FROM {prefixed_table(table_prefix, 'references')}
WHERE paper_id = :paper_id
ORDER BY ref_order
""".strip()
        ),
        {"paper_id": paper_id},
    ).mappings().all()
    return [ParsedReference(**dict(row)) for row in rows]


def write_chunks(connection, table_prefix: str, paper_id: str, chunks: list[ChunkRecord]) -> int:
    table_name = prefixed_table(table_prefix, "chunks")
    connection.execute(text(f"DELETE FROM {table_name} WHERE paper_id = :paper_id"), {"paper_id": paper_id})
    statement = text(
        f"""
INSERT INTO {table_name} (
    chunk_id,
    paper_id,
    source_paper_id,
    section_id,
    paragraph_id,
    chunk_order,
    chunk_type,
    section_title,
    section_type,
    text,
    char_count,
    page_start,
    page_end,
    coordinates,
    prev_chunk_id,
    next_chunk_id,
    source_element,
    created_at
) VALUES (
    :chunk_id,
    :paper_id,
    :source_paper_id,
    :section_id,
    :paragraph_id,
    :chunk_order,
    :chunk_type,
    :section_title,
    :section_type,
    :text,
    :char_count,
    :page_start,
    :page_end,
    :coordinates,
    :prev_chunk_id,
    :next_chunk_id,
    :source_element,
    :created_at
)
""".strip()
    )
    for chunk in chunks:
        connection.execute(statement, chunk.to_insert_params())
    return len(chunks)


def prefixed_table(table_prefix: str, suffix: str) -> str:
    validate_table_prefix(table_prefix)
    return f"{table_prefix}{suffix}"
