from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import shutil
from typing import Any, Protocol
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlparse, urlunparse
from urllib.request import url2pathname

import httpx

from core.config import Settings, get_settings


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class DownloadHttpClient(Protocol):
    def get(self, url: str, follow_redirects: bool = True, timeout: int | float | None = None, headers=None):
        ...


@dataclass(frozen=True)
class PdfResolution:
    local_path: Path
    source_uri: str
    cache_hit: bool


class PdfResolutionError(RuntimeError):
    pass


def resolve_pdf_to_cache(
    paper_id: str,
    pdf_path: str | None,
    source_url: str | None = None,
    settings: Settings | None = None,
    http_client: DownloadHttpClient | None = None,
) -> PdfResolution:
    active_settings = settings or get_settings()
    candidates = extract_pdf_candidates(pdf_path)
    if source_url and source_url.strip():
        for candidate in source_url_download_candidates(source_url.strip()):
            if candidate not in candidates:
                candidates.append(candidate)
    if not candidates:
        raise PdfResolutionError("paper has no pdf_path")

    errors: list[str] = []
    for candidate in candidates:
        try:
            return resolve_candidate_to_cache(paper_id, candidate, active_settings, http_client=http_client)
        except PdfResolutionError as exc:
            errors.append(str(exc))

    if not active_settings.pdf_download_base_url.strip():
        object_keys = [candidate for candidate in candidates if is_object_key(candidate)]
        if object_keys:
            search_hint = local_pdf_search_hint(candidates, active_settings, paper_id)
            raise PdfResolutionError(
                "Cannot download object-storage pdf_path without PDF_DOWNLOAD_BASE_URL; "
                f"first object key: {object_keys[0]}; {search_hint}"
            )
    raise PdfResolutionError("; ".join(errors) or "no usable PDF candidate")


def resolve_candidate_to_cache(
    paper_id: str,
    candidate: str,
    settings: Settings,
    http_client: DownloadHttpClient | None = None,
) -> PdfResolution:
    candidate = candidate.strip()
    if not candidate:
        raise PdfResolutionError("empty PDF candidate")

    local_file = local_path_from_candidate(candidate)
    if local_file is None:
        local_file = local_pdf_from_data_dir(candidate, settings, paper_id=paper_id)
    if local_file is not None:
        return copy_local_pdf_to_cache(paper_id, local_file, str(local_file), settings)

    if is_http_url(candidate):
        return download_pdf_to_cache(paper_id, candidate, candidate, settings, http_client=http_client)

    if settings.pdf_download_base_url.strip():
        source_uri = join_base_url(settings.pdf_download_base_url, candidate)
        return download_pdf_to_cache(paper_id, source_uri, source_uri, settings, http_client=http_client)

    raise PdfResolutionError(f"PDF candidate is not local and has no download base URL: {candidate}")


def extract_pdf_candidates(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return flatten_candidate_items(value)
    text_value = str(value).strip()
    if not text_value or text_value == "[]":
        return []
    try:
        decoded = json.loads(text_value)
    except json.JSONDecodeError:
        return [text_value]
    if isinstance(decoded, (list, tuple)):
        return flatten_candidate_items(decoded)
    if isinstance(decoded, dict):
        return flatten_candidate_items([decoded])
    return [str(decoded).strip()] if str(decoded).strip() else []


def flatten_candidate_items(items: list[Any] | tuple[Any, ...]) -> list[str]:
    candidates: list[str] = []
    for item in items:
        if item is None:
            continue
        if isinstance(item, dict):
            for key in ("url", "path", "key", "file", "pdf_path"):
                value = item.get(key)
                if value:
                    candidates.extend(extract_pdf_candidates(value))
                    break
            continue
        if isinstance(item, (list, tuple)):
            candidates.extend(flatten_candidate_items(item))
            continue
        candidate = str(item).strip()
        if candidate:
            candidates.append(candidate)
    return candidates


def source_url_download_candidates(source_url: str) -> list[str]:
    candidates: list[str] = []
    acs_pdf_url = acs_pdf_url_from_article_url(source_url)
    if acs_pdf_url:
        candidates.append(acs_pdf_url)
    candidates.append(source_url)
    return dedupe_preserving_order(candidates)


def acs_pdf_url_from_article_url(source_url: str) -> str | None:
    parsed = urlparse(source_url)
    if parsed.netloc.lower() != "pubs.acs.org":
        return None
    path = parsed.path.strip()
    if path.startswith("/doi/pdf/"):
        return with_query_param(source_url, "ref", "article_openPDF")
    if not path.startswith("/doi/"):
        return None
    doi = path[len("/doi/"):]
    if not doi:
        return None
    return urlunparse(
        parsed._replace(
            path=f"/doi/pdf/{doi}",
            query=merge_query(parsed.query, "ref", "article_openPDF"),
        )
    )


def with_query_param(url: str, key: str, value: str) -> str:
    parsed = urlparse(url)
    return urlunparse(parsed._replace(query=merge_query(parsed.query, key, value)))


def merge_query(query: str, key: str, value: str) -> str:
    params = [(k, v) for k, v in parse_qsl(query, keep_blank_values=True) if k != key]
    params.append((key, value))
    return urlencode(params)


def dedupe_preserving_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for value in values:
        if value not in seen:
            output.append(value)
            seen.add(value)
    return output


def local_path_from_candidate(candidate: str) -> Path | None:
    if candidate.lower().startswith("file://"):
        parsed = urlparse(candidate)
        path = Path(url2pathname(parsed.path))
        return path if path.is_file() else None
    path = Path(candidate)
    return path if path.is_file() else None


def local_pdf_from_data_dir(candidate: str, settings: Settings, paper_id: str | None = None) -> Path | None:
    data_dir = configured_path(settings.data_dir)
    if not data_dir.is_dir():
        return None
    names = candidate_local_pdf_names(candidate, paper_id=paper_id)
    for name in names:
        exact = data_dir / name
        if exact.is_file():
            return exact
    normalized_names = {normalize_filename(name) for name in names}
    for path in data_dir.rglob("*.pdf"):
        if normalize_filename(path.name) in normalized_names:
            return path
    doi = doi_from_candidate(candidate)
    if doi:
        return local_pdf_from_data_dir_by_doi(data_dir, doi)
    return None


def candidate_local_pdf_names(candidate: str, paper_id: str | None = None) -> list[str]:
    path_text = candidate.replace("\\", "/")
    parsed = urlparse(path_text)
    if parsed.scheme in {"http", "https", "file"}:
        path_text = parsed.path
    name = Path(unquote(path_text)).name
    names = []
    if name:
        names.append(name)
        stripped = strip_uuid_prefix(name)
        if stripped != name:
            names.append(stripped)
    for paper_name in paper_id_pdf_names(paper_id):
        names.append(paper_name)
    return dedupe_preserving_order(names)


def strip_uuid_prefix(filename: str) -> str:
    return re.sub(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}_", "", filename)


def paper_id_pdf_names(paper_id: str | None) -> list[str]:
    cleaned = (paper_id or "").strip()
    if not cleaned:
        return []
    names = [f"{cleaned}.pdf"]
    if cleaned.upper().startswith("P-") and len(cleaned) > 2:
        names.append(f"{cleaned[2:]}.pdf")
    return names


def local_pdf_search_hint(candidates: list[str], settings: Settings, paper_id: str) -> str:
    names: list[str] = []
    for candidate in candidates:
        names.extend(candidate_local_pdf_names(candidate, paper_id=paper_id))
    expected_names = ", ".join(dedupe_preserving_order(names)[:8]) or "no candidate names"
    return f"looked for local PDFs in {configured_path(settings.data_dir)} as: {expected_names}"


def doi_from_candidate(candidate: str) -> str | None:
    text = unquote(candidate)
    match = re.search(r"10\.\d{4,9}/[^\s?#]+", text, flags=re.IGNORECASE)
    if not match:
        return None
    return match.group(0).rstrip(").,;\"'<>")


def local_pdf_from_data_dir_by_doi(data_dir: Path, doi: str) -> Path | None:
    for path in data_dir.rglob("*.pdf"):
        if pdf_contains_text(path, doi):
            return path
    return None


def pdf_contains_text(path: Path, text: str) -> bool:
    needle = text.encode("utf-8")
    if not needle:
        return False
    tail = b""
    try:
        with path.open("rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    return False
                haystack = tail + chunk
                if needle in haystack:
                    return True
                tail = haystack[-max(len(needle) - 1, 0):]
    except OSError:
        return False


def normalize_filename(filename: str) -> str:
    return re.sub(r"\s+", " ", filename).strip().casefold()


def copy_local_pdf_to_cache(paper_id: str, source_path: Path, source_uri: str, settings: Settings) -> PdfResolution:
    cache_path = build_cache_path(settings.pdf_cache_dir, paper_id, source_uri, source_path.name)
    if cache_path.is_file() and cache_path.stat().st_size > 0:
        return PdfResolution(local_path=cache_path, source_uri=source_uri, cache_hit=True)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source_path, cache_path)
    return PdfResolution(local_path=cache_path, source_uri=source_uri, cache_hit=False)


def download_pdf_to_cache(
    paper_id: str,
    download_url: str,
    source_uri: str,
    settings: Settings,
    http_client: DownloadHttpClient | None = None,
) -> PdfResolution:
    filename = filename_from_url(download_url)
    cache_path = build_cache_path(settings.pdf_cache_dir, paper_id, source_uri, filename)
    if cache_path.is_file() and cache_path.stat().st_size > 0:
        return PdfResolution(local_path=cache_path, source_uri=source_uri, cache_hit=True)

    owns_client = http_client is None
    client = http_client or httpx.Client()
    try:
        response = client.get(
            download_url,
            follow_redirects=True,
            timeout=settings.pdf_download_timeout_seconds,
            headers={"User-Agent": "literature-kb/0.1 PDF resolver"},
        )
    except httpx.HTTPError as exc:
        raise PdfResolutionError(f"failed to download PDF from {download_url}: {exc}") from exc
    finally:
        close = getattr(client, "close", None)
        if owns_client and close is not None:
            close()

    status_code = int(getattr(response, "status_code", 0))
    if status_code < 200 or status_code >= 300:
        raise PdfResolutionError(f"failed to download PDF from {download_url}: HTTP {status_code}")
    content = bytes(getattr(response, "content", b""))
    content_type = str(getattr(response, "headers", {}).get("content-type", ""))
    if not is_pdf_content(content, content_type):
        raise PdfResolutionError(f"downloaded content is not a PDF from {download_url}: {content_type or 'unknown content-type'}")

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_bytes(content)
    return PdfResolution(local_path=cache_path, source_uri=source_uri, cache_hit=False)


def build_cache_path(cache_dir: str, paper_id: str, source_uri: str, filename: str) -> Path:
    digest = hashlib.sha256(source_uri.encode("utf-8")).hexdigest()[:12]
    stem = safe_filename_stem(paper_id)
    safe_name = safe_filename_stem(filename)
    if not safe_name.lower().endswith(".pdf"):
        safe_name = f"{safe_name}.pdf"
    return configured_path(cache_dir) / f"{stem}-{digest}-{safe_name}"


def configured_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else PROJECT_ROOT / path


def filename_from_url(url: str) -> str:
    parsed = urlparse(url)
    name = Path(parsed.path).name
    return name or "paper.pdf"


def is_http_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme.lower() in {"http", "https"}


def is_object_key(value: str) -> bool:
    return not is_http_url(value) and local_path_from_candidate(value) is None


def join_base_url(base_url: str, object_key: str) -> str:
    normalized_base = base_url.rstrip("/") + "/"
    normalized_key = object_key.strip().lstrip("/").replace("\\", "/")
    encoded_key = quote(normalized_key, safe="/:%@?&=+$,;~.-_")
    return normalized_base + encoded_key


def is_pdf_content(content: bytes, content_type: str) -> bool:
    return content.startswith(b"%PDF") or "pdf" in content_type.lower()


def safe_filename_stem(value: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    safe = safe.strip("._")
    return safe or "paper"
