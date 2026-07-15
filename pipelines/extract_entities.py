from __future__ import annotations

from typing import Any

from core.config import Settings, get_settings
from db.app_mysql import create_app_engine
from extraction import repositories
from extraction.entity_postprocessor import EntityPostProcessor
from extraction.entity_extractor import GlinerEntityExtractor
from extraction.models import EntityMentionCandidate, EntityRecord, ExtractionPreview, ExtractionStats
from extraction.normalizer import stable_id


ENTITY_STAGE = "entities"


def extract_entities_from_chunks(
    *,
    settings: Settings | None = None,
    app_engine: Any | None = None,
    connection: Any | None = None,
    repository: Any | None = None,
    extractor: Any | None = None,
    limit: int | None = None,
    paper_id: str | None = None,
    dry_run: bool = False,
    reprocess: bool = False,
    preview: ExtractionPreview | None = None,
) -> ExtractionStats:
    active_settings = settings or get_settings()
    active_repository = repository or repositories
    active_extractor = extractor or GlinerEntityExtractor(
        model_name=active_settings.entity_extractor_model_name,
        threshold=active_settings.entity_extractor_threshold,
    )

    if connection is not None:
        return _extract_entities_with_connection(
            connection=connection,
            settings=active_settings,
            repository=active_repository,
            extractor=active_extractor,
            limit=limit,
            paper_id=paper_id,
            dry_run=dry_run,
            reprocess=reprocess,
            preview=preview,
        )

    engine = app_engine or create_app_engine(active_settings)
    owns_engine = app_engine is None
    try:
        with engine.begin() as active_connection:
            return _extract_entities_with_connection(
                connection=active_connection,
                settings=active_settings,
                repository=active_repository,
                extractor=active_extractor,
                limit=limit,
                paper_id=paper_id,
                dry_run=dry_run,
                reprocess=reprocess,
                preview=preview,
            )
    finally:
        if owns_engine:
            engine.dispose()


def _extract_entities_with_connection(
    *,
    connection: Any,
    settings: Settings,
    repository: Any,
    extractor: Any,
    limit: int | None,
    paper_id: str | None,
    dry_run: bool,
    reprocess: bool,
    preview: ExtractionPreview | None,
) -> ExtractionStats:
    table_prefix = settings.app_table_prefix
    chunks = repository.read_extraction_chunks(
        connection,
        table_prefix,
        stage=ENTITY_STAGE,
        allowed_chunk_types=_split_csv(settings.extraction_allowed_chunk_types),
        paper_id=paper_id,
        limit=limit,
        reprocess=reprocess,
    )
    stats = ExtractionStats(stage=ENTITY_STAGE)
    processor = EntityPostProcessor()

    for chunk in chunks:
        stats.processed_chunks += 1
        try:
            candidates = list(extractor.extract(chunk.text))
            postprocess_result = processor.process(candidates)
            accepted_mentions = postprocess_result.accepted
            for mention in accepted_mentions:
                entity_id = _entity_id_for_mention(mention)
                mention_id = _mention_id_for_chunk(chunk.chunk_id, mention)
                aliases = postprocess_result.aliases_by_key.get((mention.normalized_name, mention.entity_type))
                entity = EntityRecord(
                    entity_id=entity_id,
                    canonical_name=mention.mention_text,
                    normalized_name=mention.normalized_name,
                    entity_type=mention.entity_type,
                    first_seen_year=chunk.year,
                    confidence=mention.confidence,
                    aliases=aliases,
                )

                if not dry_run:
                    repository.upsert_entity(connection, table_prefix, entity)
                    repository.insert_entity_mention(
                        connection,
                        table_prefix,
                        mention_id,
                        entity_id,
                        chunk,
                        mention,
                    )
                if preview is not None:
                    preview.add_entity(entity, chunk)
                    preview.add_entity_mention(mention_id, entity_id, chunk, mention)

                stats.inserted_entities += 1
                stats.inserted_entity_mentions += 1

            if not dry_run:
                repository.write_extraction_job(
                    connection,
                    table_prefix,
                    stage=ENTITY_STAGE,
                    chunk_id=chunk.chunk_id,
                    paper_id=chunk.paper_id,
                    status="success",
                    processed_count=len(accepted_mentions),
                )
        except Exception as exc:
            stats.failed_chunks += 1
            if not dry_run:
                repository.write_extraction_job(
                    connection,
                    table_prefix,
                    stage=ENTITY_STAGE,
                    chunk_id=chunk.chunk_id,
                    paper_id=chunk.paper_id,
                    status="failed",
                    processed_count=0,
                    error_message=str(exc),
                )

    return stats


def _split_csv(value: str | tuple[str, ...] | list[str]) -> tuple[str, ...]:
    if isinstance(value, (tuple, list)):
        items = value
    else:
        items = str(value).split(",")
    parsed = tuple(str(item).strip() for item in items if str(item).strip())
    return parsed or ("abstract", "body")


def _entity_id_for_mention(mention: EntityMentionCandidate) -> str:
    return stable_id("entity", mention.normalized_name, mention.entity_type)


def _mention_id_for_chunk(chunk_id: str, mention: EntityMentionCandidate) -> str:
    return stable_id(
        "mention",
        chunk_id,
        mention.normalized_name,
        mention.entity_type,
        mention.start_char,
        mention.end_char,
    )
