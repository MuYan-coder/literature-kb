from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import hashlib
import re

from app.schemas.parsed import ParsedDocument, ParsedParagraph, ParsedSection
from chunking.text_utils import char_count, join_paragraphs, normalize_whitespace
from grobid.tei_parser import record_id


@dataclass(frozen=True)
class ChunkingConfig:
    min_chars: int = 300
    target_chars: int = 1200
    max_chars: int = 2200
    overlap_chars: int = 200


@dataclass
class ChunkRecord:
    chunk_id: str
    paper_id: str
    source_paper_id: str
    section_id: str | None
    paragraph_id: str | None
    chunk_order: int
    chunk_type: str
    section_title: str | None
    section_type: str | None
    text: str
    char_count: int
    page_start: int | None = None
    page_end: int | None = None
    coordinates: str | None = None
    prev_chunk_id: str | None = None
    next_chunk_id: str | None = None
    source_element: str | None = None
    created_at: datetime | None = None

    def to_insert_params(self, created_at: datetime | None = None) -> dict[str, object]:
        return {
            "chunk_id": self.chunk_id,
            "paper_id": self.paper_id,
            "source_paper_id": self.source_paper_id,
            "section_id": self.section_id,
            "paragraph_id": self.paragraph_id,
            "chunk_order": self.chunk_order,
            "chunk_type": self.chunk_type,
            "section_title": self.section_title,
            "section_type": self.section_type,
            "text": self.text,
            "char_count": self.char_count,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "coordinates": self.coordinates,
            "prev_chunk_id": self.prev_chunk_id,
            "next_chunk_id": self.next_chunk_id,
            "source_element": self.source_element,
            "created_at": created_at or self.created_at or datetime.now(),
        }


class EvidenceChunker:
    def __init__(self, source_paper_id: str, config: ChunkingConfig | None = None) -> None:
        self.source_paper_id = source_paper_id
        self.config = config or ChunkingConfig()

    def build_chunks(self, doc: ParsedDocument) -> list[ChunkRecord]:
        chunks: list[ChunkRecord] = []
        abstract = normalize_whitespace(doc.abstract)
        if abstract:
            chunks.append(
                self.make_chunk(
                    doc=doc,
                    chunk_type="abstract",
                    text=abstract,
                    section_id=None,
                    paragraph_id=None,
                    section_title="Abstract",
                    section_type="abstract",
                    source_element="abstract",
                )
            )

        for section in doc.sections:
            chunks.extend(self.build_body_chunks(doc, section))

        for figure in doc.figures:
            text = normalize_whitespace(figure.caption)
            if not text:
                continue
            chunks.append(
                self.make_chunk(
                    doc=doc,
                    chunk_type="figure_caption",
                    text=text,
                    section_id=None,
                    paragraph_id=None,
                    section_title=figure.label,
                    section_type="figure",
                    page_start=figure.page_start,
                    page_end=figure.page_end,
                    coordinates=figure.coordinates,
                    source_element="figure",
                )
            )

        for table in doc.tables:
            text = normalize_whitespace(table.caption)
            if table.table_text:
                table_text = normalize_whitespace(table.table_text)
                if table_text:
                    text = f"{text}\n\n{table_text}" if text else table_text
            if not text:
                continue
            chunks.append(
                self.make_chunk(
                    doc=doc,
                    chunk_type="table_caption",
                    text=text,
                    section_id=None,
                    paragraph_id=None,
                    section_title=table.label,
                    section_type="table",
                    page_start=table.page_start,
                    page_end=table.page_end,
                    coordinates=table.coordinates,
                    source_element="table",
                )
            )

        for reference in doc.references:
            text = normalize_whitespace(reference.raw_citation or reference.title)
            if not text:
                continue
            chunks.append(
                self.make_chunk(
                    doc=doc,
                    chunk_type="reference",
                    text=text,
                    section_id=None,
                    paragraph_id=None,
                    section_title="References",
                    section_type="references",
                    source_element="reference",
                )
            )

        self.assign_order_and_links(chunks)
        return chunks

    def build_body_chunks(self, doc: ParsedDocument, section: ParsedSection) -> list[ChunkRecord]:
        output: list[ChunkRecord] = []
        batch: list[ParsedParagraph] = []
        for paragraph in section.paragraphs:
            text = normalize_whitespace(paragraph.text)
            if not text:
                continue
            tentative_text = join_paragraphs([item.text for item in batch] + [text])
            if batch and char_count(tentative_text) > self.config.max_chars:
                output.append(self.body_chunk_from_batch(doc, section, batch))
                batch = [paragraph]
            else:
                batch.append(paragraph)
                if char_count(tentative_text) >= self.config.target_chars:
                    output.append(self.body_chunk_from_batch(doc, section, batch))
                    batch = []
        if batch:
            output.append(self.body_chunk_from_batch(doc, section, batch))
        return output

    def body_chunk_from_batch(self, doc: ParsedDocument, section: ParsedSection, paragraphs: list[ParsedParagraph]) -> ChunkRecord:
        first = paragraphs[0]
        text = join_paragraphs(paragraph.text for paragraph in paragraphs)
        return self.make_chunk(
            doc=doc,
            chunk_type="body",
            text=text,
            section_id=section.section_id or record_id("S", doc.paper_id, section.section_order),
            paragraph_id=first.paragraph_id or record_id("P", doc.paper_id, first.paragraph_order),
            section_title=section.section_title,
            section_type=section.section_type,
            page_start=first_non_none(paragraph.page_start for paragraph in paragraphs),
            page_end=last_non_none(paragraph.page_end for paragraph in paragraphs),
            coordinates=merge_coordinates(paragraph.coordinates for paragraph in paragraphs),
            source_element="paragraph",
        )

    def make_chunk(
        self,
        doc: ParsedDocument,
        chunk_type: str,
        text: str,
        section_id: str | None,
        paragraph_id: str | None,
        section_title: str | None,
        section_type: str | None,
        page_start: int | None = None,
        page_end: int | None = None,
        coordinates: str | None = None,
        source_element: str | None = None,
    ) -> ChunkRecord:
        cleaned = normalize_whitespace(text)
        return ChunkRecord(
            chunk_id=stable_chunk_id(doc.paper_id, chunk_type, section_id, paragraph_id, cleaned),
            paper_id=doc.paper_id,
            source_paper_id=self.source_paper_id,
            section_id=section_id,
            paragraph_id=paragraph_id,
            chunk_order=0,
            chunk_type=chunk_type,
            section_title=section_title,
            section_type=section_type,
            text=cleaned,
            char_count=char_count(cleaned),
            page_start=page_start,
            page_end=page_end,
            coordinates=coordinates,
            source_element=source_element,
        )

    def assign_order_and_links(self, chunks: list[ChunkRecord]) -> None:
        for index, chunk in enumerate(chunks):
            chunk.chunk_order = index + 1
            chunk.prev_chunk_id = chunks[index - 1].chunk_id if index > 0 else None
            chunk.next_chunk_id = chunks[index + 1].chunk_id if index < len(chunks) - 1 else None


def stable_chunk_id(paper_id: str, chunk_type: str, section_id: str | None, paragraph_id: str | None, text: str) -> str:
    safe_paper_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", paper_id.strip()) or "paper"
    digest = hashlib.sha1("|".join([paper_id, chunk_type, section_id or "", paragraph_id or "", text]).encode("utf-8")).hexdigest()[:12]
    raw = f"C-{safe_paper_id}-{digest}"
    return raw[:64]


def first_non_none(values) -> int | None:
    for value in values:
        if value is not None:
            return value
    return None


def last_non_none(values) -> int | None:
    last = None
    for value in values:
        if value is not None:
            last = value
    return last


def merge_coordinates(values) -> str | None:
    items = [value for value in values if value]
    return ";".join(items) if items else None
