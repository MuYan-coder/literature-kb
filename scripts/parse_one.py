from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime
import json
from pathlib import Path
import re
import sys
import uuid
from typing import Callable

from sqlalchemy import text
from sqlalchemy.engine import Engine


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.config import Settings, get_settings
from db.app_mysql import create_app_engine
from db.models import validate_table_prefix
from grobid.client import GrobidClient, save_tei_xml
from grobid.pdf_resolver import PdfResolution, resolve_pdf_to_cache
from grobid.tei_parser import GrobidTEIParser, write_parsed_document


@dataclass(frozen=True)
class PaperForParsing:
    paper_id: str
    source_paper_id: str
    pdf_path: str
    source_url: str | None = None


@dataclass(frozen=True)
class ExistingSuccessfulParse:
    job_id: str
    tei_path: str
    grobid_status_code: int | None = None


@dataclass(frozen=True)
class ParseOneResult:
    status: str
    paper_id: str
    job_id: str | None = None
    source_paper_id: str | None = None
    pdf_path: str | None = None
    local_pdf_path: str | None = None
    grobid_status_code: int | None = None
    tei_path: str | None = None
    error_message: str | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


class ParseOneError(RuntimeError):
    pass


class GrobidProcessingError(ParseOneError):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


PdfResolver = Callable[[str, str | None, str | None, Settings], Path | PdfResolution]


def build_parse_job_id(paper_id: str) -> str:
    safe_paper_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", paper_id.strip()) or "paper"
    suffix = uuid.uuid4().hex[:12]
    prefix = f"PJ-{safe_paper_id}"
    max_prefix_length = 64 - len(suffix) - 1
    return f"{prefix[:max_prefix_length]}-{suffix}"


def papers_table_name(table_prefix: str) -> str:
    validate_table_prefix(table_prefix)
    return f"{table_prefix}papers"


def parse_jobs_table_name(table_prefix: str) -> str:
    validate_table_prefix(table_prefix)
    return f"{table_prefix}parse_jobs"


def read_paper_for_parsing(connection, table_prefix: str, paper_id: str) -> PaperForParsing | None:
    result = connection.execute(
        text(
            f"""
SELECT paper_id, source_paper_id, pdf_path, url
FROM {papers_table_name(table_prefix)}
WHERE paper_id = :paper_id
""".strip()
        ),
        {"paper_id": paper_id},
    )
    row = result.mappings().first()
    if row is None:
        return None
    return PaperForParsing(
        paper_id=str(row["paper_id"]),
        source_paper_id=str(row["source_paper_id"]),
        pdf_path=str(row["pdf_path"] or ""),
        source_url=str(row["url"] or "") or None,
    )


def read_existing_successful_parse_job(connection, table_prefix: str, paper_id: str) -> ExistingSuccessfulParse | None:
    result = connection.execute(
        text(
            f"""
SELECT job_id, grobid_status_code, tei_path
FROM {parse_jobs_table_name(table_prefix)}
WHERE paper_id = :paper_id AND status = 'success' AND tei_path IS NOT NULL
ORDER BY finished_at DESC, started_at DESC
LIMIT 1
""".strip()
        ),
        {"paper_id": paper_id},
    )
    if result is None:
        return None
    row = result.mappings().first()
    if row is None or not row["tei_path"]:
        return None
    return ExistingSuccessfulParse(
        job_id=str(row["job_id"]),
        tei_path=str(row["tei_path"]),
        grobid_status_code=row["grobid_status_code"],
    )


def insert_parse_job(connection, table_prefix: str, job_id: str, paper: PaperForParsing, started_at: datetime) -> None:
    connection.execute(
        text(
            f"""
INSERT INTO {parse_jobs_table_name(table_prefix)} (
    job_id,
    paper_id,
    source_paper_id,
    pdf_path,
    status,
    grobid_status_code,
    parser_name,
    tei_path,
    error_message,
    started_at,
    finished_at
) VALUES (
    :job_id,
    :paper_id,
    :source_paper_id,
    :pdf_path,
    :status,
    :grobid_status_code,
    :parser_name,
    :tei_path,
    :error_message,
    :started_at,
    :finished_at
)
""".strip()
        ),
        {
            "job_id": job_id,
            "paper_id": paper.paper_id,
            "source_paper_id": paper.source_paper_id,
            "pdf_path": paper.pdf_path or "",
            "status": "running",
            "grobid_status_code": None,
            "parser_name": "grobid",
            "tei_path": None,
            "error_message": None,
            "started_at": started_at,
            "finished_at": None,
        },
    )


def finish_parse_job(
    connection,
    table_prefix: str,
    job_id: str,
    status: str,
    grobid_status_code: int | None,
    tei_path: str | None,
    error_message: str | None,
    finished_at: datetime,
) -> None:
    connection.execute(
        text(
            f"""
UPDATE {parse_jobs_table_name(table_prefix)}
SET status = :status,
    grobid_status_code = :grobid_status_code,
    tei_path = :tei_path,
    error_message = :error_message,
    finished_at = :finished_at
WHERE job_id = :job_id
""".strip()
        ),
        {
            "job_id": job_id,
            "status": status,
            "grobid_status_code": grobid_status_code,
            "tei_path": tei_path,
            "error_message": error_message,
            "finished_at": finished_at,
        },
    )


def run_parse_one(
    paper_id: str,
    settings: Settings | None = None,
    app_engine: Engine | None = None,
    grobid_client: GrobidClient | None = None,
    pdf_resolver: PdfResolver | None = None,
    force: bool = False,
) -> ParseOneResult:
    active_settings = settings or get_settings()
    engine = app_engine or create_app_engine(active_settings)
    owns_engine = app_engine is None
    client = grobid_client or GrobidClient.from_settings(active_settings)
    owns_client = grobid_client is None
    resolver = pdf_resolver or default_pdf_resolver
    table_prefix = active_settings.app_table_prefix

    try:
        with engine.begin() as connection:
            paper = read_paper_for_parsing(connection, table_prefix, paper_id)
        if paper is None:
            return ParseOneResult(status="not_found", paper_id=paper_id, error_message="paper_id was not found")

        if not force:
            with engine.begin() as connection:
                existing_parse = read_existing_successful_parse_job(connection, table_prefix, paper.paper_id)
            if existing_parse is not None and Path(existing_parse.tei_path).is_file():
                return ParseOneResult(
                    status="skipped",
                    paper_id=paper.paper_id,
                    job_id=existing_parse.job_id,
                    source_paper_id=paper.source_paper_id,
                    pdf_path=paper.pdf_path,
                    grobid_status_code=existing_parse.grobid_status_code,
                    tei_path=existing_parse.tei_path,
                )

        job_id = build_parse_job_id(paper.paper_id)
        with engine.begin() as connection:
            insert_parse_job(connection, table_prefix, job_id, paper, started_at=datetime.now())

        grobid_status_code: int | None = None
        tei_path: str | None = None
        local_pdf_path: str | None = None
        error_message: str | None = None
        status = "success"

        try:
            pdf_file = coerce_resolved_pdf_path(
                resolver(paper.paper_id, paper.pdf_path, paper.source_url, active_settings)
            )
            local_pdf_path = str(pdf_file)
            response = client.process_fulltext_document(pdf_file, settings=active_settings)
            grobid_status_code = response.status_code
            if response.status_code < 200 or response.status_code >= 300:
                raise GrobidProcessingError(
                    f"GROBID processFulltextDocument returned HTTP {response.status_code}",
                    status_code=response.status_code,
                )
            if not response.tei_xml.strip():
                raise GrobidProcessingError("GROBID returned empty TEI XML", status_code=response.status_code)
            tei_path = str(save_tei_xml(paper.paper_id, response.tei_xml, settings=active_settings))
            parsed_doc = GrobidTEIParser().parse(paper.paper_id, tei_path)
            with engine.begin() as connection:
                write_parsed_document(connection, table_prefix, parsed_doc)
        except Exception as exc:
            status = "failed"
            grobid_status_code = getattr(exc, "status_code", grobid_status_code)
            error_message = str(exc)

        with engine.begin() as connection:
            finish_parse_job(
                connection,
                table_prefix,
                job_id,
                status=status,
                grobid_status_code=grobid_status_code,
                tei_path=tei_path,
                error_message=error_message,
                finished_at=datetime.now(),
            )

        return ParseOneResult(
            status=status,
            paper_id=paper.paper_id,
            job_id=job_id,
            source_paper_id=paper.source_paper_id,
            pdf_path=paper.pdf_path,
            local_pdf_path=local_pdf_path,
            grobid_status_code=grobid_status_code,
            tei_path=tei_path,
            error_message=error_message,
        )
    finally:
        if owns_client:
            client.close()
        if owns_engine:
            engine.dispose()


def default_pdf_resolver(paper_id: str, pdf_path: str | None, source_url: str | None, settings: Settings) -> PdfResolution:
    return resolve_pdf_to_cache(paper_id=paper_id, pdf_path=pdf_path, source_url=source_url, settings=settings)


def coerce_resolved_pdf_path(resolved: Path | PdfResolution) -> Path:
    if isinstance(resolved, PdfResolution):
        return resolved.local_path
    return Path(resolved)


def resolve_pdf_path(pdf_path: str) -> Path:
    resolved = resolve_pdf_to_cache("paper", pdf_path)
    return resolved.local_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Parse one synced paper PDF with GROBID and save TEI XML.")
    parser.add_argument("--paper-id", required=True, help="paper_id from the app papers table, for example P-123.")
    parser.add_argument("--force", action="store_true", help="Reparse even if a successful TEI already exists.")
    args = parser.parse_args(argv)

    result = run_parse_one(args.paper_id, force=args.force)
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2, default=str))
    return 0 if result.status in {"success", "skipped"} else 1


if __name__ == "__main__":
    raise SystemExit(main())

