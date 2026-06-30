from __future__ import annotations

import json
from typing import Any, Iterable

from pydantic import ValidationError

from core.config import Settings, get_settings
from extraction.llm_client import OpenAICompatibleClient
from extraction.models import EntityMentionCandidate, ExtractionChunkRecord, KnowledgeUnitCandidate
from extraction.normalizer import find_evidence_span, stable_hash, stable_id
from extraction.unit_schema import KnowledgeUnitBatch


KNOWLEDGE_UNIT_PROMPT_TEMPLATE = """你是科技文献知识抽取助手。请从给定论文片段中抽取“技术知识单元”。

知识单元类型只允许：
1. 研究问题：论文关注或试图解决的问题
2. 技术方法：论文采用、提出、改进的方法、模型、工艺或系统方案
3. 实验条件：实验环境、材料、数据、设备、任务条件
4. 性能指标：用于评价技术效果的指标
5. 关键瓶颈：论文明确指出的限制、挑战、难点、不足
6. 未来方向：论文展望的后续研究方向
7. 结论判断：论文给出的结论性观点或发现

要求：
- 只抽取片段中明确表达的信息。
- 每个知识单元必须包含 evidence_text。
- evidence_text 必须是原文中的连续片段，不能改写。
- content 可以用中文概括，但不能加入原文没有的信息。
- 不要抽取普通背景介绍。
- 不确定时不要抽。
- 输出严格 JSON，不要输出解释文字。

论文标题：
{title}

章节：
{section}

候选技术实体：
{entity_mentions}

论文片段：
{text}

请输出如下 JSON：
{{
  "units": [
    {{
      "unit_type": "...",
      "content": "...",
      "evidence_text": "...",
      "related_entity_mentions": ["..."],
      "claim_scope": "文献事实/实验结果/作者观点/未来展望/模型归纳/不确定",
      "confidence": 0.0
    }}
  ]
}}
"""


class KnowledgeUnitExtractor:
    def __init__(
        self,
        llm_client: Any | None = None,
        max_units_per_chunk: int | None = None,
        settings: Settings | None = None,
    ) -> None:
        active_settings = settings
        if active_settings is None and llm_client is None:
            active_settings = get_settings()

        self.llm_client = llm_client or OpenAICompatibleClient(settings=active_settings)
        if max_units_per_chunk is not None:
            self.max_units_per_chunk = int(max_units_per_chunk)
        elif active_settings is not None:
            self.max_units_per_chunk = int(active_settings.knowledge_unit_max_per_chunk)
        else:
            self.max_units_per_chunk = 8
        self.last_error: str | None = None

    def build_messages(
        self,
        chunk: ExtractionChunkRecord,
        entity_mentions: Iterable[EntityMentionCandidate | str | dict[str, Any]] | None = None,
    ) -> list[dict[str, str]]:
        prompt = KNOWLEDGE_UNIT_PROMPT_TEMPLATE.format(
            title=chunk.title,
            section=_format_section(chunk),
            entity_mentions=json.dumps(_entity_mention_texts(entity_mentions or []), ensure_ascii=False),
            text=chunk.text,
        )
        return [{"role": "user", "content": prompt}]

    def extract(
        self,
        chunk: ExtractionChunkRecord,
        entity_mentions: Iterable[EntityMentionCandidate | str | dict[str, Any]] | None = None,
    ) -> list[KnowledgeUnitCandidate]:
        self.last_error = None
        messages = self.build_messages(chunk, entity_mentions)
        try:
            response_text = self.llm_client.complete_json(messages)
        except Exception as exc:
            self.last_error = f"LLM completion failed: {exc}"
            return []

        try:
            payload = json.loads(response_text)
        except json.JSONDecodeError as exc:
            self.last_error = f"Invalid JSON response: {exc}"
            return []

        try:
            batch = KnowledgeUnitBatch.model_validate(payload)
        except ValidationError as exc:
            self.last_error = f"Invalid knowledge unit response: {exc}"
            return []

        units: list[KnowledgeUnitCandidate] = []
        for unit in batch.units:
            span = find_evidence_span(chunk.text, unit.evidence_text)
            if span is None:
                continue
            evidence_start, evidence_end = span
            unit_hash = stable_hash(
                chunk.chunk_id,
                unit.unit_type,
                unit.content,
                unit.evidence_text,
            )
            units.append(
                KnowledgeUnitCandidate(
                    unit_id=stable_id("unit", unit_hash),
                    unit_hash=unit_hash,
                    unit_type=unit.unit_type,
                    content=unit.content,
                    evidence_text=unit.evidence_text,
                    evidence_start_char=evidence_start,
                    evidence_end_char=evidence_end,
                    related_entity_mentions=list(unit.related_entity_mentions),
                    claim_scope=unit.claim_scope,
                    confidence=unit.confidence,
                    extractor="llm",
                )
            )

        units.sort(key=lambda unit: unit.confidence or 0.0, reverse=True)
        if self.max_units_per_chunk < 1:
            return []
        return units[: self.max_units_per_chunk]


def _format_section(chunk: ExtractionChunkRecord) -> str:
    section_parts = [part for part in (chunk.section_type, chunk.section_title) if part]
    return " / ".join(section_parts)


def _entity_mention_texts(
    entity_mentions: Iterable[EntityMentionCandidate | str | dict[str, Any]],
) -> list[str]:
    texts: list[str] = []
    for mention in entity_mentions:
        if isinstance(mention, str):
            text = mention
        elif isinstance(mention, dict):
            text = str(mention.get("mention_text") or mention.get("text") or "")
        else:
            text = str(getattr(mention, "mention_text", ""))
        if text:
            texts.append(text)
    return texts
