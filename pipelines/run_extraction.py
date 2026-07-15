from __future__ import annotations

from extraction.models import ExtractionPreview, ExtractionStats
from pipelines.extract_entities import extract_entities_from_chunks
from pipelines.extract_knowledge_units import extract_knowledge_units_from_chunks


ENTITY_STAGE = "entities"
UNIT_STAGE = "units"
ALL_STAGE = "all"
VALID_STAGES = (ENTITY_STAGE, UNIT_STAGE, ALL_STAGE)


def run_extraction_pipeline(
    *,
    stage: str = ALL_STAGE,
    limit: int | None = None,
    paper_id: str | None = None,
    dry_run: bool = False,
    reprocess: bool = False,
    preview: ExtractionPreview | None = None,
) -> ExtractionStats:
    normalized_stage = str(stage).strip().lower()
    kwargs = {
        "limit": limit,
        "paper_id": paper_id,
        "dry_run": dry_run,
        "reprocess": reprocess,
    }
    if preview is not None:
        kwargs["preview"] = preview

    if normalized_stage == ENTITY_STAGE:
        return extract_entities_from_chunks(**kwargs)
    if normalized_stage == UNIT_STAGE:
        return extract_knowledge_units_from_chunks(**kwargs)
    if normalized_stage == ALL_STAGE:
        entity_stats = extract_entities_from_chunks(**kwargs)
        unit_stats = extract_knowledge_units_from_chunks(**kwargs)
        return _combine_stats(ALL_STAGE, (entity_stats, unit_stats))

    raise ValueError(f"Unsupported extraction stage: {stage}")


def _combine_stats(stage: str, stats_items: tuple[ExtractionStats, ...]) -> ExtractionStats:
    combined = ExtractionStats(stage=stage)
    for stats in stats_items:
        combined.processed_chunks += stats.processed_chunks
        combined.inserted_entities += stats.inserted_entities
        combined.inserted_entity_mentions += stats.inserted_entity_mentions
        combined.inserted_knowledge_units += stats.inserted_knowledge_units
        combined.inserted_unit_entity_links += stats.inserted_unit_entity_links
        combined.failed_chunks += stats.failed_chunks
    return combined
