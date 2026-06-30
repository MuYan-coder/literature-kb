from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
import sys
from typing import Any, Iterable, Mapping

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from core.config import Settings, get_settings
from db.app_mysql import create_app_engine
from db.models import validate_table_prefix
from db.source_mysql import create_source_engine


STANDARD_FIELDS = (
    "source_paper_id",
    "title",
    "abstract",
    "keywords",
    "authors",
    "institutions",
    "year",
    "venue",
    "doi",
    "url",
    "pdf_path",
    "language",
)
REQUIRED_SOURCE_FIELDS = {"source_paper_id", "title"}

SOURCE_FIELD_SETTING_NAMES = {
    "source_paper_id": "source_field_paper_id",
    "title": "source_field_title",
    "abstract": "source_field_abstract",
    "keywords": "source_field_keywords",
    "authors": "source_field_authors",
    "institutions": "source_field_institutions",
    "year": "source_field_year",
    "venue": "source_field_venue",
    "doi": "source_field_doi",
    "url": "source_field_url",
    "pdf_path": "source_field_pdf_path",
    "language": "source_field_language",
}


@dataclass(frozen=True)
class SourceQuery:
    sql: str
    params: dict[str, Any]


@dataclass(frozen=True)
class PaperRecord:
    source_paper_id: str
    title: str
    abstract: str | None = None
    keywords: str | None = None
    authors: str | None = None
    institutions: str | None = None
    year: int | None = None
    venue: str | None = None
    doi: str | None = None
    url: str | None = None
    pdf_path: str | None = None
    language: str | None = None
    source_updated_at: datetime | None = None

    @property
    def paper_id(self) -> str:
        return f"P-{self.source_paper_id}"

    @property
    def missing_pdf(self) -> bool:
        return not bool(str(self.pdf_path or "").strip())

    def to_upsert_params(self, synced_at: datetime | None = None) -> dict[str, Any]:
        return {
            "paper_id": self.paper_id,
            "source_paper_id": self.source_paper_id,
            "title": self.title,
            "abstract": self.abstract,
            "keywords": self.keywords,
            "authors": self.authors,
            "institutions": self.institutions,
            "year": self.year,
            "venue": self.venue,
            "doi": self.doi,
            "url": self.url,
            "pdf_path": self.pdf_path,
            "language": self.language,
            "source_updated_at": self.source_updated_at,
            "synced_at": synced_at or datetime.now(),
        }


@dataclass(frozen=True)
class SourceRowsSummary:
    total: int
    valid_count: int
    skipped: int
    missing_pdf: int
    records: tuple[PaperRecord, ...]


@dataclass(frozen=True)
class SyncResult:
    total: int
    synced: int
    skipped: int
    failed: int
    missing_pdf: int
    only_with_pdf: bool
    existing: int = 0
    new_only: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DryRunResult:
    total: int
    would_sync: int
    skipped: int
    missing_pdf: int
    only_with_pdf: bool
    existing: int = 0
    new_only: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SyncPapersError(RuntimeError):
    pass


class SourceFieldMappingError(SyncPapersError):
    pass


def build_source_query(
    settings: Settings,
    limit: int | None = None,
    only_with_pdf: bool = False,
    available_columns: set[str] | None = None,
    offset: int | None = None,
) -> SourceQuery:
    params: dict[str, Any] = {}
    if settings.source_paper_sql.strip():
        sql = f"SELECT * FROM (\n{settings.source_paper_sql.strip()}\n) AS source_papers WHERE 1=1"
        pdf_expression = "pdf_path"
    else:
        table_name = quote_identifier(settings.source_paper_table)
        available = {column.lower() for column in available_columns} if available_columns is not None else None
        select_items = []
        pdf_expression = "NULL"
        for standard_field in STANDARD_FIELDS:
            source_field = getattr(settings, SOURCE_FIELD_SETTING_NAMES[standard_field])
            expression = source_field_expression(
                standard_field=standard_field,
                source_field=source_field,
                available_columns=available,
                only_with_pdf=only_with_pdf,
            )
            if standard_field == "pdf_path":
                pdf_expression = expression
            select_items.append(f"{expression} AS {standard_field}")
        sql = "SELECT\n  " + ",\n  ".join(select_items) + f"\nFROM {table_name}\nWHERE 1=1"

    if only_with_pdf:
        if pdf_expression == "NULL":
            raise SourceFieldMappingError("SOURCE_FIELD_PDF_PATH must map to an existing source column when --only-with-pdf is used")
        sql += f"\n  AND {pdf_expression} IS NOT NULL AND {pdf_expression} <> '' AND TRIM({pdf_expression}) <> '[]'"
    sql += "\nORDER BY source_paper_id"
    if limit is not None:
        sql += "\nLIMIT :limit"
        params["limit"] = int(limit)
    if offset is not None:
        offset_value = int(offset)
        if offset_value < 0:
            raise ValueError("offset must not be negative")
        if limit is None:
            sql += "\nLIMIT 18446744073709551615"
        sql += "\nOFFSET :offset"
        params["offset"] = offset_value
    return SourceQuery(sql=sql, params=params)


def source_field_expression(
    standard_field: str,
    source_field: str | None,
    available_columns: set[str] | None,
    only_with_pdf: bool,
) -> str:
    if not source_field:
        if standard_field in REQUIRED_SOURCE_FIELDS or (standard_field == "pdf_path" and only_with_pdf):
            raise SourceFieldMappingError(f"{SOURCE_FIELD_SETTING_NAMES[standard_field]} is required")
        return "NULL"
    if available_columns is not None and source_field.lower() not in available_columns:
        if standard_field in REQUIRED_SOURCE_FIELDS or (standard_field == "pdf_path" and only_with_pdf):
            raise SourceFieldMappingError(
                f"{SOURCE_FIELD_SETTING_NAMES[standard_field]}={source_field!r} does not exist in SOURCE_PAPER_TABLE"
            )
        return "NULL"
    return quote_identifier(source_field)


def read_source_rows(
    source_engine: Engine,
    settings: Settings,
    limit: int | None = None,
    only_with_pdf: bool = False,
    offset: int | None = None,
) -> list[dict[str, Any]]:
    with source_engine.connect() as connection:
        available_columns = None
        if not settings.source_paper_sql.strip():
            available_columns = get_source_table_columns(connection, settings.source_paper_table)
        query = build_source_query(
            settings,
            limit=limit,
            only_with_pdf=only_with_pdf,
            available_columns=available_columns,
            offset=offset,
        )
        result = connection.execute(text(query.sql), query.params)
        return [dict(row._mapping) for row in result]


def get_source_table_columns(connection, table_name: str) -> set[str]:
    rows = connection.execute(
        text(
            "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :table_name"
        ),
        {"table_name": table_name},
    ).fetchall()
    return {str(row[0]) for row in rows}


def summarize_source_rows(rows: Iterable[Mapping[str, Any]]) -> SourceRowsSummary:
    total = 0
    skipped = 0
    missing_pdf = 0
    records: list[PaperRecord] = []
    for row in rows:
        total += 1
        record = map_source_row(row)
        if record is None:
            skipped += 1
            continue
        if record.missing_pdf:
            missing_pdf += 1
        records.append(record)
    return SourceRowsSummary(
        total=total,
        valid_count=len(records),
        skipped=skipped,
        missing_pdf=missing_pdf,
        records=tuple(records),
    )


def map_source_row(row: Mapping[str, Any]) -> PaperRecord | None:
    title = normalize_text(row.get("title"))
    if not title:
        return None
    source_paper_id = normalize_text(row.get("source_paper_id"))
    if not source_paper_id:
        return None
    return PaperRecord(
        source_paper_id=source_paper_id,
        title=title,
        abstract=normalize_text(row.get("abstract")),
        keywords=normalize_text(row.get("keywords")),
        authors=normalize_text(row.get("authors")),
        institutions=normalize_text(row.get("institutions")),
        year=normalize_year(row.get("year")),
        venue=normalize_text(row.get("venue")),
        doi=normalize_text(row.get("doi")),
        url=normalize_text(row.get("url")),
        pdf_path=normalize_pdf_path(row.get("pdf_path")),
        language=normalize_text(row.get("language")),
        source_updated_at=row.get("source_updated_at"),
    )


def upsert_paper_records(app_engine: Engine, table_prefix: str, records: Iterable[PaperRecord]) -> tuple[int, int]:
    statement = build_paper_upsert_statement(table_prefix)
    synced = 0
    failed = 0
    synced_at = datetime.now()
    with app_engine.begin() as connection:
        for record in records:
            try:
                connection.execute(statement, record.to_upsert_params(synced_at=synced_at))
                synced += 1
            except SQLAlchemyError:
                failed += 1
    return synced, failed


def read_existing_source_paper_ids(app_engine: Engine, table_prefix: str) -> set[str]:
    table_name = papers_table_name(table_prefix)
    with app_engine.connect() as connection:
        rows = connection.execute(text(f"SELECT source_paper_id FROM {table_name}")).fetchall()
    ids: set[str] = set()
    for row in rows:
        source_paper_id = normalize_text(row[0])
        if source_paper_id:
            ids.add(source_paper_id)
    return ids


def collect_source_rows_for_sync(
    source_engine: Engine,
    app_engine: Engine,
    settings: Settings,
    limit: int | None,
    only_with_pdf: bool,
    new_only: bool,
) -> tuple[SourceRowsSummary, int]:
    if not new_only:
        rows = read_source_rows(source_engine, settings, limit=limit, only_with_pdf=only_with_pdf)
        return summarize_source_rows(rows), 0

    existing_source_ids = read_existing_source_paper_ids(app_engine, settings.app_table_prefix)
    selected_records: list[PaperRecord] = []
    selected_source_ids: set[str] = set()
    total = 0
    skipped = 0
    missing_pdf = 0
    existing = 0
    offset = 0
    batch_limit = int(limit) if limit is not None else 1000

    while True:
        if limit is not None and len(selected_records) >= limit:
            break
        rows = read_source_rows(
            source_engine,
            settings,
            limit=batch_limit,
            only_with_pdf=only_with_pdf,
            offset=offset,
        )
        if not rows:
            break

        offset += len(rows)
        summary = summarize_source_rows(rows)
        total += summary.total
        skipped += summary.skipped
        missing_pdf += summary.missing_pdf

        for record in summary.records:
            if record.source_paper_id in existing_source_ids or record.source_paper_id in selected_source_ids:
                existing += 1
                continue
            selected_records.append(record)
            selected_source_ids.add(record.source_paper_id)
            if limit is not None and len(selected_records) >= limit:
                break

    return (
        SourceRowsSummary(
            total=total,
            valid_count=len(selected_records),
            skipped=skipped,
            missing_pdf=missing_pdf,
            records=tuple(selected_records),
        ),
        existing,
    )


def build_paper_upsert_statement(table_prefix: str):
    table_name = papers_table_name(table_prefix)
    return text(
        f"""
INSERT INTO {table_name} (
    paper_id,
    source_paper_id,
    title,
    abstract,
    keywords,
    authors,
    institutions,
    year,
    venue,
    doi,
    url,
    pdf_path,
    language,
    source_updated_at,
    synced_at
) VALUES (
    :paper_id,
    :source_paper_id,
    :title,
    :abstract,
    :keywords,
    :authors,
    :institutions,
    :year,
    :venue,
    :doi,
    :url,
    :pdf_path,
    :language,
    :source_updated_at,
    :synced_at
)
ON DUPLICATE KEY UPDATE
    title = VALUES(title),
    abstract = VALUES(abstract),
    keywords = VALUES(keywords),
    authors = VALUES(authors),
    institutions = VALUES(institutions),
    year = VALUES(year),
    venue = VALUES(venue),
    doi = VALUES(doi),
    url = VALUES(url),
    pdf_path = VALUES(pdf_path),
    language = VALUES(language),
    source_updated_at = VALUES(source_updated_at),
    synced_at = VALUES(synced_at)
""".strip()
    )


def sync_papers_from_mysql(
    settings: Settings | None = None,
    limit: int | None = None,
    only_with_pdf: bool = False,
    dry_run: bool = False,
    new_only: bool = False,
) -> SyncResult | DryRunResult:
    active_settings = settings or get_settings()
    source_engine = create_source_engine(active_settings)
    app_engine = create_app_engine(active_settings)
    try:
        summary, existing = collect_source_rows_for_sync(
            source_engine=source_engine,
            app_engine=app_engine,
            settings=active_settings,
            limit=limit,
            only_with_pdf=only_with_pdf,
            new_only=new_only,
        )
        if dry_run:
            return DryRunResult(
                total=summary.total,
                would_sync=summary.valid_count,
                skipped=summary.skipped,
                missing_pdf=summary.missing_pdf,
                only_with_pdf=only_with_pdf,
                existing=existing,
                new_only=new_only,
            )
        synced, failed = upsert_paper_records(app_engine, active_settings.app_table_prefix, summary.records)
        return SyncResult(
            total=summary.total,
            synced=synced,
            skipped=summary.skipped,
            failed=failed,
            missing_pdf=summary.missing_pdf,
            only_with_pdf=only_with_pdf,
            existing=existing,
            new_only=new_only,
        )
    finally:
        source_engine.dispose()
        app_engine.dispose()


def papers_table_name(table_prefix: str) -> str:
    validate_table_prefix(table_prefix)
    return f"{table_prefix}papers"


def quote_identifier(identifier: str) -> str:
    validate_identifier(identifier)
    return "`" + identifier.replace("`", "``") + "`"


def validate_identifier(identifier: str) -> None:
    if not identifier or not all(part.replace("_", "a").isalnum() for part in identifier.split(".")):
        raise ValueError(f"Unsafe SQL identifier: {identifier!r}")


def normalize_text(value: Any) -> str | None:
    if value is None:
        return None
    text_value = str(value).strip()
    return text_value or None


def normalize_pdf_path(value: Any) -> str | None:
    text_value = normalize_text(value)
    if text_value == "[]":
        return None
    return text_value


def normalize_year(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def result_to_dict(result: SyncResult | DryRunResult) -> dict[str, Any]:
    return result.to_dict()


if __name__ == "__main__":
    project_root = Path(__file__).resolve().parents[1]
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))
    parser = argparse.ArgumentParser(description="Sync papers from SOURCE_DATABASE_URL to APP_DATABASE_URL.")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--only-with-pdf", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--new-only", action="store_true")
    args = parser.parse_args()
    output = sync_papers_from_mysql(
        limit=args.limit,
        only_with_pdf=args.only_with_pdf,
        dry_run=args.dry_run,
        new_only=args.new_only,
    )
    print(result_to_dict(output))

