from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import re
from typing import Any


PREVIEW_COLLECTIONS = ("entities", "entity_mentions", "knowledge_units", "unit_entity_links")


@dataclass(frozen=True)
class ExtractionChunkRecord:
    chunk_id: str
    paper_id: str
    source_paper_id: str
    title: str
    year: int | None
    chunk_type: str
    section_title: str | None
    section_type: str | None
    text: str
    page_start: int | None
    page_end: int | None
    chunk_order: int | None = None


@dataclass(frozen=True)
class EntityMentionCandidate:
    mention_text: str
    normalized_name: str
    entity_type: str
    start_char: int | None
    end_char: int | None
    confidence: float | None = None
    source_label: str | None = None


@dataclass(frozen=True)
class EntityRecord:
    entity_id: str
    canonical_name: str
    normalized_name: str
    entity_type: str
    first_seen_year: int | None = None
    confidence: float | None = None
    aliases: str | None = None
    definition: str | None = None
    source: str = "gliner"
    review_status: str = "unreviewed"


@dataclass(frozen=True)
class KnowledgeUnitCandidate:
    unit_id: str
    unit_hash: str
    unit_type: str
    content: str
    evidence_text: str
    evidence_start_char: int | None = None
    evidence_end_char: int | None = None
    related_entity_mentions: list[str] = field(default_factory=list)
    claim_scope: str = "不确定"
    confidence: float | None = None
    extractor: str = "llm"
    review_status: str = "unreviewed"


@dataclass(frozen=True)
class UnitEntityLinkCandidate:
    unit_id: str
    entity_id: str
    role: str
    match_source: str
    confidence: float | None = None


@dataclass
class ExtractionStats:
    stage: str = ""
    processed_chunks: int = 0
    inserted_entities: int = 0
    inserted_entity_mentions: int = 0
    inserted_knowledge_units: int = 0
    inserted_unit_entity_links: int = 0
    failed_chunks: int = 0

    def to_dict(self) -> dict[str, int | str]:
        return asdict(self)


@dataclass
class ExtractionPreview:
    max_items: int = 200
    entities: list[dict[str, Any]] = field(default_factory=list)
    entity_mentions: list[dict[str, Any]] = field(default_factory=list)
    knowledge_units: list[dict[str, Any]] = field(default_factory=list)
    unit_entity_links: list[dict[str, Any]] = field(default_factory=list)
    truncated: dict[str, bool] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.max_items = int(self.max_items)
        for collection in PREVIEW_COLLECTIONS:
            self.truncated.setdefault(collection, False)

    def add_entity(self, entity: EntityRecord, chunk: ExtractionChunkRecord) -> None:
        self._add(
            "entities",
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
                "paper_id": chunk.paper_id,
                "source_paper_id": chunk.source_paper_id,
                "chunk_id": chunk.chunk_id,
            },
        )

    def add_entity_mention(
        self,
        mention_id: str,
        entity_id: str,
        chunk: ExtractionChunkRecord,
        mention: EntityMentionCandidate,
        extractor: str = "gliner",
    ) -> None:
        context_before, context_after = _context_window(chunk.text, mention.start_char, mention.end_char)
        self._add(
            "entity_mentions",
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
                "context_before": context_before,
                "context_after": context_after,
                "context_sentence": _context_sentence(chunk.text, mention.start_char, mention.end_char, mention.mention_text),
                "confidence": mention.confidence,
                "extractor": extractor,
            },
        )

    def add_knowledge_unit(self, chunk: ExtractionChunkRecord, unit: KnowledgeUnitCandidate) -> None:
        self._add(
            "knowledge_units",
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
            },
        )

    def add_unit_entity_link(self, link: UnitEntityLinkCandidate) -> None:
        self._add(
            "unit_entity_links",
            {
                "unit_id": link.unit_id,
                "entity_id": link.entity_id,
                "role": link.role,
                "match_source": link.match_source,
                "confidence": link.confidence,
            },
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "entities": list(self.entities),
            "entity_mentions": list(self.entity_mentions),
            "knowledge_units": list(self.knowledge_units),
            "unit_entity_links": list(self.unit_entity_links),
            "truncated": {collection: bool(self.truncated.get(collection)) for collection in PREVIEW_COLLECTIONS},
        }

    def _add(self, collection: str, item: dict[str, Any]) -> None:
        rows = getattr(self, collection)
        if self.max_items <= 0 or len(rows) >= self.max_items:
            self.truncated[collection] = True
            return
        rows.append(item)


def _context_window(
    text: str | None,
    start: int | None,
    end: int | None,
    window: int = 80,
) -> tuple[str | None, str | None]:
    if text is None or start is None or end is None:
        return None, None
    value = str(text)
    try:
        start_index = int(start)
        end_index = int(end)
    except (TypeError, ValueError):
        return None, None
    if start_index < 0 or end_index < start_index:
        return None, None
    start_index = min(start_index, len(value))
    end_index = min(end_index, len(value))
    return value[max(0, start_index - window) : start_index], value[end_index : end_index + window]


def _context_sentence(text: str | None, start: int | None, end: int | None, mention_text: str) -> str | None:
    if text is None or start is None or end is None:
        return None
    value = str(text)
    try:
        start_index = int(start)
        end_index = int(end)
    except (TypeError, ValueError):
        return None
    if start_index < 0 or end_index < start_index:
        return None
    start_index = min(start_index, len(value))
    end_index = min(end_index, len(value))

    sentence_start = _sentence_start(value, start_index)
    sentence_end = _sentence_end(value, end_index)
    sentence = value[sentence_start:sentence_end].strip()
    if sentence:
        return sentence

    before, after = _context_window(value, start_index, end_index)
    if before is None or after is None:
        return None
    return f"{before}{mention_text}{after}".strip()


def _sentence_start(text: str, start: int) -> int:
    boundary = max(text.rfind(marker, 0, start) for marker in (".", "?", "!", "\n"))
    return 0 if boundary < 0 else boundary + 1


def _sentence_end(text: str, end: int) -> int:
    candidates = [match.start() + 1 for match in re.finditer(r"[.!?\n]", text[end:])]
    if not candidates:
        return len(text)
    return end + min(candidates)
