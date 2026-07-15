from __future__ import annotations

from dataclasses import dataclass, field, replace
import re
from typing import Iterable

from extraction.models import EntityMentionCandidate
from extraction.normalizer import normalize_entity_name


DOCUMENT_ARTIFACT_EXACT = {
    "manuscript",
    "scheme",
    "figure",
    "fig",
    "table",
    "entry",
    "entries",
    "supporting information",
    "supplementary information",
}

DOCUMENT_ARTIFACT_PATTERNS = (
    r"^scheme\s+\d+[a-z]?$",
    r"^(fig|figure)\.?\s+\d+[a-z]?$",
    r"^table\s+\d+[a-z]?$",
    r"^entry\s+\d+[a-z]?$",
    r"^section\s+\d+(\.\d+)*$",
)

UNIT_ONLY_TERMS = {
    "kcal/mol",
    "kj/mol",
    "mol%",
    "mol %",
    "mmol",
    "mm",
    "m",
    "h",
    "min",
    "\u00b0c",
    "c",
    "%",
}

VALUE_ONLY_PATTERNS = (
    r"^\d+(\.\d+)?\s*(kcal/mol|kj/mol|mol%|mol %|mmol|mm|m|h|min|%)\b",
    r"^\d+(\.\d+)?\s*(kcal/mol|kj/mol)\s+barrier$",
)

BARE_GENERIC_TERMS = {
    "substrate",
    "substrates",
    "yield",
    "yields",
    "barrier",
    "efficiency",
    "method",
    "methods",
    "approach",
    "approaches",
    "result",
    "results",
    "paper",
    "study",
    "experiment",
    "reaction",
    "process",
    "system",
    "model",
    "example",
    "examples",
}

KNOWN_BAD_PHRASES = {
    "orthogonal examples",
    "reaction scope",
    "thermodynamics",
}

ALIAS_CANONICAL_MAP = {
    "dtbp": {
        "canonical_name": "di-tert-butyl peroxide",
        "normalized_name": "di tert butyl peroxide",
        "entity_type": "材料对象",
        "aliases": "DTBP",
    },
    "di tert butyl peroxide dtbp": {
        "canonical_name": "di-tert-butyl peroxide",
        "normalized_name": "di tert butyl peroxide",
        "entity_type": "材料对象",
        "aliases": "DTBP",
    },
    "cross dehydrogenative coupling cdc processes": {
        "canonical_name": "cross-dehydrogenative coupling processes",
        "normalized_name": "cross dehydrogenative coupling processes",
        "entity_type": "工艺过程",
        "aliases": "CDC",
    },
}

TYPE_CORRECTIONS_EXACT = {
    "dtbp": "材料对象",
    "di tert butyl peroxide": "材料对象",
    "di tert butyl peroxide dtbp": "材料对象",
    "bond strength": "性能指标",
    "activation barrier": "性能指标",
    "activation barriers": "性能指标",
    "isolated yield": "性能指标",
    "nmr yield": "性能指标",
    "selectivity": "性能指标",
    "δg°": "性能指标",
    "δδg ‡": "性能指标",
    "cross dehydrogenative coupling processes": "工艺过程",
    "cross dehydrogenative coupling reactions": "工艺过程",
    "hat step": "工艺过程",
    "hat steps": "工艺过程",
    "hat process": "工艺过程",
    "hat processes": "工艺过程",
    "hat events": "工艺过程",
    "catalytic cycle": "工艺过程",
    "mechanistic studies": "技术方法",
    "control experiments": "技术方法",
    "reaction progression plots": "技术方法",
    "computational evaluation": "技术方法",
    "atomistic simulations": "技术方法",
    "nmr analysis": "技术方法",
    "substrate pairs": "材料对象",
}

TYPE_CORRECTION_PATTERNS = (
    (r"\b(reagent|reagents|oxidant|precatalyst|complex|intermediate|aldehyde|aldehydes|alkene|alkenes|pyridine|benzene|nickel|zinc|peroxide)\b", "材料对象"),
    (r"\b(yield|selectivity|barrier|bond strength|δg|δδg)\b", "性能指标"),
    (r"\b(process|processes|reaction|reactions|cycle|step|steps|capture|catalysis)\b", "工艺过程"),
    (r"\b(analysis|evaluation|simulation|simulations|studies|experiments|method|methods)\b", "技术方法"),
    (r"\b(application|applications|use case|operating environment)\b", "应用场景"),
)

TYPE_CONFIDENCE_THRESHOLDS = {
    "材料对象": 0.50,
    "性能指标": 0.60,
    "工艺过程": 0.60,
    "技术方法": 0.60,
    "技术对象": 0.65,
    "技术问题": 0.70,
    "系统平台": 0.60,
    "应用场景": 0.60,
}


@dataclass(frozen=True)
class EntityPostprocessDecision:
    keep: bool
    candidate: EntityMentionCandidate | None
    reason: str
    original_text: str
    original_type: str
    corrected_type: str | None = None
    aliases: str | None = None


@dataclass(frozen=True)
class EntityPostprocessResult:
    accepted: list[EntityMentionCandidate]
    decisions: list[EntityPostprocessDecision]
    aliases_by_key: dict[tuple[str, str], str] = field(default_factory=dict)


class EntityPostProcessor:
    def process(self, candidates: Iterable[EntityMentionCandidate]) -> EntityPostprocessResult:
        accepted: list[EntityMentionCandidate] = []
        decisions: list[EntityPostprocessDecision] = []
        aliases_by_key: dict[tuple[str, str], str] = {}

        for candidate in candidates:
            reason = _hard_reject_reason(candidate)
            if reason:
                decisions.append(
                    EntityPostprocessDecision(
                        keep=False,
                        candidate=None,
                        reason=reason,
                        original_text=candidate.mention_text,
                        original_type=candidate.entity_type,
                    )
                )
                continue

            processed, alias = _normalize_alias(candidate)
            processed = _correct_type(processed)

            if _is_below_type_threshold(candidate, processed):
                decisions.append(
                    EntityPostprocessDecision(
                        keep=False,
                        candidate=None,
                        reason="below_type_threshold",
                        original_text=candidate.mention_text,
                        original_type=candidate.entity_type,
                        corrected_type=processed.entity_type if processed.entity_type != candidate.entity_type else None,
                        aliases=alias,
                    )
                )
                continue

            if alias:
                aliases_by_key[(processed.normalized_name, processed.entity_type)] = alias

            decision_reason = _decision_reason(candidate, processed, alias)
            decisions.append(
                EntityPostprocessDecision(
                    keep=True,
                    candidate=processed,
                    reason=decision_reason,
                    original_text=candidate.mention_text,
                    original_type=candidate.entity_type,
                    corrected_type=processed.entity_type if processed.entity_type != candidate.entity_type else None,
                    aliases=alias,
                )
            )
            accepted.append(processed)

        return EntityPostprocessResult(accepted=accepted, decisions=decisions, aliases_by_key=aliases_by_key)


def has_bad_boundary(text: str | None) -> bool:
    value = str(text or "").strip()
    lowered = value.casefold()
    if len(value) > 80:
        return True
    if re.search(r"[.!?]\s+\w", value):
        return True
    if " the combination of " in lowered:
        return True
    if ";" in value:
        return True
    return False


def _hard_reject_reason(candidate: EntityMentionCandidate) -> str | None:
    normalized = normalize_entity_name(candidate.mention_text)

    if _is_document_artifact(normalized):
        return "document_artifact"
    if has_bad_boundary(candidate.mention_text):
        return "bad_boundary"
    if _is_unit_or_value_only(normalized):
        return "unit_or_value_only"
    if normalized in BARE_GENERIC_TERMS:
        return "bare_generic"
    if normalized in KNOWN_BAD_PHRASES:
        return "known_bad_phrase"
    return None


def _normalize_alias(candidate: EntityMentionCandidate) -> tuple[EntityMentionCandidate, str | None]:
    alias_key = _alias_key(candidate.mention_text)
    alias_record = ALIAS_CANONICAL_MAP.get(alias_key)
    if alias_record:
        return (
            replace(
                candidate,
                mention_text=alias_record["canonical_name"],
                normalized_name=alias_record["normalized_name"],
                entity_type=alias_record["entity_type"],
            ),
            alias_record["aliases"],
        )

    bracket_alias = _extract_parenthesized_alias(candidate.mention_text)
    if not bracket_alias:
        return candidate, None

    canonical_name, alias = bracket_alias
    normalized_name = _alias_key(canonical_name)
    if _is_document_artifact(normalized_name) or normalized_name in BARE_GENERIC_TERMS:
        return candidate, None

    return (
        replace(
            candidate,
            mention_text=canonical_name,
            normalized_name=normalized_name,
        ),
        alias,
    )


def _correct_type(candidate: EntityMentionCandidate) -> EntityMentionCandidate:
    normalized = _alias_key(candidate.normalized_name or candidate.mention_text)
    corrected_type = TYPE_CORRECTIONS_EXACT.get(normalized)
    if corrected_type is None:
        corrected_type = _pattern_type_correction(normalized)
    if corrected_type is None:
        return candidate
    return replace(
        candidate,
        normalized_name=normalized,
        entity_type=corrected_type,
    )


def _pattern_type_correction(normalized: str) -> str | None:
    for pattern, entity_type in TYPE_CORRECTION_PATTERNS:
        if re.search(pattern, normalized, flags=re.IGNORECASE):
            return entity_type
    return None


def _is_below_type_threshold(original: EntityMentionCandidate, processed: EntityMentionCandidate) -> bool:
    confidence = _confidence_value(original.confidence)
    return confidence < _confidence_threshold(original, processed)


def _confidence_value(value: float | None) -> float:
    if value is None:
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _confidence_threshold(original: EntityMentionCandidate, processed: EntityMentionCandidate) -> float:
    thresholds = [_threshold_for_type(processed.entity_type)]
    if original.entity_type != processed.entity_type:
        # Keep corrections conservative: a high-risk original label should not get a lower gate for free.
        thresholds.append(_threshold_for_type(original.entity_type))
    return max(thresholds)


def _threshold_for_type(entity_type: str | None) -> float:
    return TYPE_CONFIDENCE_THRESHOLDS.get(str(entity_type or ""), 0.0)


def _decision_reason(
    original: EntityMentionCandidate,
    processed: EntityMentionCandidate,
    alias: str | None,
) -> str:
    if alias:
        return "alias_normalized"
    if processed.entity_type != original.entity_type:
        return "type_corrected"
    return "accepted"


def _alias_key(value: str | None) -> str:
    normalized = normalize_entity_name(value)
    normalized = re.sub(r"[()]", " ", normalized)
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized.strip()


def _extract_parenthesized_alias(text: str | None) -> tuple[str, str] | None:
    match = re.match(r"^(?P<prefix>.+?)\s*\((?P<alias>[A-Z]{2,8})\)(?P<suffix>.*)$", str(text or "").strip())
    if not match:
        return None
    prefix = match.group("prefix").strip()
    alias = match.group("alias").strip()
    suffix = match.group("suffix").strip()
    canonical_name = " ".join(part for part in (prefix, suffix) if part)
    if not canonical_name:
        return None
    return canonical_name, alias


def _is_document_artifact(normalized: str) -> bool:
    if normalized in DOCUMENT_ARTIFACT_EXACT:
        return True
    return any(re.search(pattern, normalized, flags=re.IGNORECASE) for pattern in DOCUMENT_ARTIFACT_PATTERNS)


def _is_unit_or_value_only(normalized: str) -> bool:
    if normalized in UNIT_ONLY_TERMS:
        return True
    return any(re.search(pattern, normalized, flags=re.IGNORECASE) for pattern in VALUE_ONLY_PATTERNS)


__all__ = [
    "ALIAS_CANONICAL_MAP",
    "BARE_GENERIC_TERMS",
    "DOCUMENT_ARTIFACT_EXACT",
    "DOCUMENT_ARTIFACT_PATTERNS",
    "EntityPostProcessor",
    "EntityPostprocessDecision",
    "EntityPostprocessResult",
    "KNOWN_BAD_PHRASES",
    "TYPE_CONFIDENCE_THRESHOLDS",
    "TYPE_CORRECTIONS_EXACT",
    "TYPE_CORRECTION_PATTERNS",
    "UNIT_ONLY_TERMS",
    "VALUE_ONLY_PATTERNS",
    "has_bad_boundary",
]
