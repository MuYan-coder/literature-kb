from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Iterable, Protocol

import httpx

from core.config import Settings, get_settings


class HttpClient(Protocol):
    def get(self, url: str, timeout: int | float | None = None):
        ...

    def post(self, url: str, files=None, data=None, headers=None, timeout: int | float | None = None):
        ...


@dataclass(frozen=True)
class GrobidFulltextResult:
    status_code: int
    tei_xml: str


class GrobidClient:
    def __init__(
        self,
        base_url: str,
        timeout_seconds: int,
        http_client: HttpClient | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self._http_client = http_client or httpx.Client(trust_env=False)
        self._owns_http_client = http_client is None

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> "GrobidClient":
        active_settings = settings or get_settings()
        return cls(
            base_url=active_settings.grobid_base_url,
            timeout_seconds=active_settings.grobid_timeout_seconds,
        )

    def close(self) -> None:
        close = getattr(self._http_client, "close", None)
        if self._owns_http_client and close is not None:
            close()

    def __enter__(self) -> "GrobidClient":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def is_alive(self) -> bool:
        try:
            response = self._http_client.get(self._api_url("isalive"), timeout=self.timeout_seconds)
        except httpx.HTTPError:
            return False
        body = str(getattr(response, "text", "")).strip().lower()
        if getattr(response, "status_code", None) != 200:
            return False
        return body not in {"false", "0", "unavailable"}

    def process_fulltext_document(
        self,
        pdf_path: str | Path,
        settings: Settings | None = None,
    ) -> GrobidFulltextResult:
        active_settings = settings or get_settings()
        path = Path(pdf_path)
        data = build_httpx_form_data(active_settings)
        with path.open("rb") as pdf_handle:
            files = {"input": (path.name, pdf_handle, "application/pdf")}
            response = self._http_client.post(
                self._api_url("processFulltextDocument"),
                files=files,
                data=data,
                headers={"Accept": "application/xml"},
                timeout=self.timeout_seconds,
            )
        return GrobidFulltextResult(
            status_code=int(getattr(response, "status_code", 0)),
            tei_xml=str(getattr(response, "text", "")),
        )

    def _api_url(self, service: str) -> str:
        return f"{self.base_url}/api/{service.lstrip('/')}"


def build_fulltext_form_data(settings: Settings | None = None) -> list[tuple[str, str]]:
    active_settings = settings or get_settings()
    data: list[tuple[str, str]] = []
    add_flag(data, "generateIDs", active_settings.grobid_generate_ids)
    add_flag(data, "consolidateHeader", active_settings.grobid_consolidate_header)
    add_flag(data, "consolidateCitations", active_settings.grobid_consolidate_citations)
    add_flag(data, "includeRawCitations", active_settings.grobid_include_raw_citations)
    add_flag(data, "includeRawAffiliations", active_settings.grobid_include_raw_affiliations)
    add_flag(data, "segmentSentences", active_settings.grobid_segment_sentences)
    for coordinate in parse_tei_coordinates(active_settings.grobid_tei_coordinates):
        data.append(("teiCoordinates", coordinate))
    return data


def build_httpx_form_data(settings: Settings | None = None) -> dict[str, str | list[str]]:
    form_data: dict[str, str | list[str]] = {}
    for key, value in build_fulltext_form_data(settings):
        existing = form_data.get(key)
        if existing is None:
            form_data[key] = value
        elif isinstance(existing, list):
            existing.append(value)
        else:
            form_data[key] = [existing, value]
    return form_data


def add_flag(data: list[tuple[str, str]], field_name: str, enabled: int | bool) -> None:
    if bool(int(enabled)):
        data.append((field_name, "1"))


def parse_tei_coordinates(value: str | Iterable[str] | None) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        raw_items = value.split(",")
    else:
        raw_items = list(value)
    return [str(item).strip() for item in raw_items if str(item).strip()]


def save_tei_xml(paper_id: str, tei_xml: str, settings: Settings | None = None) -> Path:
    active_settings = settings or get_settings()
    tei_dir = Path(active_settings.tei_dir)
    tei_dir.mkdir(parents=True, exist_ok=True)
    tei_path = tei_dir / f"{safe_filename_stem(paper_id)}.tei.xml"
    tei_path.write_text(tei_xml, encoding="utf-8")
    return tei_path


def safe_filename_stem(value: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    return safe or "paper"
