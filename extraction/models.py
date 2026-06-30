from __future__ import annotations

from dataclasses import asdict, dataclass, field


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
