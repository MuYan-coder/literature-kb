from __future__ import annotations

from typing import Any

from core.config import Settings, get_settings
from db.app_mysql import create_app_engine
from extraction import repositories
from extraction.linker import KnowledgeUnitEntityLinker
from extraction.models import ExtractionPreview, ExtractionStats
from extraction.unit_extractor import KnowledgeUnitExtractor


UNIT_STAGE = "units"


def extract_knowledge_units_from_chunks(
    *,
    settings: Settings | None = None,
    app_engine: Any | None = None,
    connection: Any | None = None,
    repository: Any | None = None,
    unit_extractor: Any | None = None,
    linker: Any | None = None,
    limit: int | None = None,
    paper_id: str | None = None,
    dry_run: bool = False,
    reprocess: bool = False,
    preview: ExtractionPreview | None = None,
) -> ExtractionStats:
    active_settings = settings or get_settings()
    active_repository = repository or repositories
    active_unit_extractor = unit_extractor or KnowledgeUnitExtractor(settings=active_settings)
    active_linker = linker or KnowledgeUnitEntityLinker()

    if connection is not None:
        return _extract_knowledge_units_with_connection(
            connection=connection,
            settings=active_settings,
            repository=active_repository,
            unit_extractor=active_unit_extractor,
            linker=active_linker,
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
            return _extract_knowledge_units_with_connection(
                connection=active_connection,
                settings=active_settings,
                repository=active_repository,
                unit_extractor=active_unit_extractor,
                linker=active_linker,
                limit=limit,
                paper_id=paper_id,
                dry_run=dry_run,
                reprocess=reprocess,
                preview=preview,
            )
    finally:
        if owns_engine:
            engine.dispose()


def _extract_knowledge_units_with_connection(
    *,
    connection: Any,
    settings: Settings,
    repository: Any,
    unit_extractor: Any,
    linker: Any,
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
        stage=UNIT_STAGE,
        allowed_chunk_types=_split_csv(settings.extraction_allowed_chunk_types),
        paper_id=paper_id,
        limit=limit,
        reprocess=reprocess,
    )
    stats = ExtractionStats(stage=UNIT_STAGE)

    for chunk in chunks:
        stats.processed_chunks += 1
        try:
            entity_mentions = repository.read_entity_mentions_for_chunk(
                connection,
                table_prefix,
                chunk.chunk_id,
            )
            units = list(unit_extractor.extract(chunk, entity_mentions))
            extractor_error = getattr(unit_extractor, "last_error", None)
            if extractor_error:
                raise RuntimeError(str(extractor_error))

            for unit in units:
                if not dry_run:
                    repository.upsert_knowledge_unit(connection, table_prefix, chunk, unit)
                if preview is not None:
                    preview.add_knowledge_unit(chunk, unit)
                stats.inserted_knowledge_units += 1

                links = list(linker.link(unit, entity_mentions))
                for link in links:
                    if not dry_run:
                        repository.insert_unit_entity_link(connection, table_prefix, link)
                    if preview is not None:
                        preview.add_unit_entity_link(link)
                    stats.inserted_unit_entity_links += 1

            if not dry_run:
                repository.write_extraction_job(
                    connection,
                    table_prefix,
                    stage=UNIT_STAGE,
                    chunk_id=chunk.chunk_id,
                    paper_id=chunk.paper_id,
                    status="success",
                    processed_count=len(units),
                )
        except Exception as exc:
            stats.failed_chunks += 1
            if not dry_run:
                repository.write_extraction_job(
                    connection,
                    table_prefix,
                    stage=UNIT_STAGE,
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
