from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from extraction.constants import CLAIM_SCOPES, KNOWLEDGE_UNIT_TYPES


class KnowledgeUnit(BaseModel):
    unit_type: str
    content: str
    evidence_text: str
    related_entity_mentions: list[str] = Field(default_factory=list)
    claim_scope: str = "不确定"
    confidence: float = Field(ge=0.0, le=1.0)

    @field_validator("unit_type")
    @classmethod
    def validate_unit_type(cls, value: str) -> str:
        if value not in KNOWLEDGE_UNIT_TYPES:
            allowed = ", ".join(KNOWLEDGE_UNIT_TYPES)
            raise ValueError(f"unit_type must be one of: {allowed}")
        return value

    @field_validator("claim_scope")
    @classmethod
    def validate_claim_scope(cls, value: str) -> str:
        if value not in CLAIM_SCOPES:
            allowed = ", ".join(CLAIM_SCOPES)
            raise ValueError(f"claim_scope must be one of: {allowed}")
        return value


class KnowledgeUnitBatch(BaseModel):
    units: list[KnowledgeUnit] = Field(default_factory=list)
