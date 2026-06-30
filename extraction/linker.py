from __future__ import annotations

from typing import Any, Iterable

from extraction.constants import UNIT_TYPE_ROLE_MAP
from extraction.models import KnowledgeUnitCandidate, UnitEntityLinkCandidate
from extraction.normalizer import normalize_entity_name


class KnowledgeUnitEntityLinker:
    def link(
        self,
        unit: KnowledgeUnitCandidate,
        entity_mentions: Iterable[Any],
    ) -> list[UnitEntityLinkCandidate]:
        return link_unit_entities(unit, entity_mentions)


def link_unit_entities(
    unit: KnowledgeUnitCandidate,
    entity_mentions: Iterable[Any],
) -> list[UnitEntityLinkCandidate]:
    role = UNIT_TYPE_ROLE_MAP.get(unit.unit_type)
    if not role:
        return []

    links: list[UnitEntityLinkCandidate] = []
    seen: set[tuple[str, str, str]] = set()
    for mention in entity_mentions:
        entity_id = _value(mention, "entity_id")
        mention_text = _mention_text(mention)
        if not entity_id or not mention_text:
            continue

        match_source = _match_source(unit, mention_text)
        if match_source is None:
            continue

        key = (unit.unit_id, str(entity_id), role)
        if key in seen:
            continue
        seen.add(key)
        links.append(
            UnitEntityLinkCandidate(
                unit_id=unit.unit_id,
                entity_id=str(entity_id),
                role=role,
                match_source=match_source,
                confidence=_optional_float(_value(mention, "confidence")),
            )
        )

    return links


def _match_source(unit: KnowledgeUnitCandidate, mention_text: str) -> str | None:
    normalized_mention = normalize_entity_name(mention_text)
    related_mentions = {normalize_entity_name(value) for value in unit.related_entity_mentions}
    if normalized_mention in related_mentions:
        return "related_entity_mentions"
    if _contains_mention(unit.content, mention_text):
        return "content"
    if _contains_mention(unit.evidence_text, mention_text):
        return "evidence_text"
    return None


def _contains_mention(value: str | None, mention_text: str) -> bool:
    normalized_value = normalize_entity_name(value)
    normalized_mention = normalize_entity_name(mention_text)
    return bool(normalized_value and normalized_mention and normalized_mention in normalized_value)


def _mention_text(mention: Any) -> str:
    for key in ("mention_text", "normalized_mention", "normalized_name", "text"):
        value = _value(mention, key)
        if value:
            return str(value)
    return ""


def _value(source: Any, key: str) -> Any:
    if isinstance(source, dict):
        return source.get(key)
    return getattr(source, key, None)


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    return float(value)
