from __future__ import annotations

from typing import Any


DEFAULT_API_BASE_URL = "http://localhost:8000"
SEARCH_MODES = ("keyword", "vector", "hybrid")
SECTION_TYPE_OPTIONS = (
    "",
    "abstract",
    "introduction",
    "related_work",
    "methods",
    "results_discussion",
    "results",
    "discussion",
    "conclusion",
    "future_work",
    "acknowledgements",
    "references",
    "supporting_information",
    "figure",
    "table",
    "other",
    "unknown",
)
CHUNK_TYPE_OPTIONS = ("", "abstract", "body", "figure_caption", "table_caption", "reference")
EXTRACTION_STAGE_OPTIONS = ("entities", "units", "all")
EXTRACTION_STAGE_LABELS = {
    "entities": "Entities",
    "units": "Knowledge Units",
    "all": "Entities + Knowledge Units",
}
WORKFLOW_TIMEOUT_SECONDS = 600.0
DEFAULT_PAPER_SYNC_DRY_RUN = False
DEFAULT_PAPER_SYNC_NEW_ONLY = True
DEFAULT_EXTRACTION_DRY_RUN = True
DEFAULT_EXTRACTION_PREVIEW_LIMIT = 200
EXTRACTION_PREVIEW_TABLES = (
    ("entities", "Entities"),
    ("entity_mentions", "Entity Mentions"),
    ("knowledge_units", "Knowledge Units"),
    ("unit_entity_links", "Unit-Entity Links"),
    ("latent_concepts", "Latent Concepts"),
    ("latent_concept_units", "Latent Concept Units"),
)


def clean_optional_value(value: Any) -> Any | None:
    if value is None:
        return None
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return value


def build_search_params(query: str, mode: str, top_k: int, filters: dict[str, Any]) -> dict[str, Any]:
    params: dict[str, Any] = {
        "q": query.strip(),
        "mode": mode,
        "top_k": int(top_k),
    }
    for key, value in filters.items():
        cleaned = clean_optional_value(value)
        if cleaned is not None:
            params[key] = cleaned
    return params


def build_paper_sync_payload(limit: int | None, only_with_pdf: bool, dry_run: bool, new_only: bool) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "only_with_pdf": bool(only_with_pdf),
        "dry_run": bool(dry_run),
        "new_only": bool(new_only),
    }
    if limit is not None:
        payload["limit"] = int(limit)
    return payload


def build_parse_payload(force: bool) -> dict[str, Any]:
    return {"force": bool(force)}


def build_index_init_payload(index: str | None) -> dict[str, Any]:
    cleaned = clean_optional_value(index)
    return {"index": cleaned} if cleaned is not None else {}


def build_index_sync_payload(limit: int, reindex: bool, index: str | None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "limit": int(limit),
        "reindex": bool(reindex),
    }
    cleaned = clean_optional_value(index)
    if cleaned is not None:
        payload["index"] = cleaned
    return payload


def build_extraction_payload(
    stage: str,
    limit: int | None,
    paper_id: str | None,
    dry_run: bool,
    reprocess: bool,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "stage": str(stage).strip().lower(),
        "dry_run": bool(dry_run),
        "reprocess": bool(reprocess),
        "preview_limit": DEFAULT_EXTRACTION_PREVIEW_LIMIT,
    }
    if limit is not None:
        payload["limit"] = int(limit)
    cleaned = clean_optional_value(paper_id)
    if cleaned is not None:
        payload["paper_id"] = cleaned
    return payload


def build_latent_discovery_payload(limit: int | None, dry_run: bool) -> dict[str, Any]:
    payload: dict[str, Any] = {"dry_run": bool(dry_run), "preview_limit": DEFAULT_EXTRACTION_PREVIEW_LIMIT}
    if limit is not None:
        payload["limit"] = int(limit)
    return payload


def format_extraction_stage(stage: str) -> str:
    return EXTRACTION_STAGE_LABELS.get(stage, stage)


def build_extraction_preview_tables(payload: dict[str, Any]) -> list[tuple[str, list[dict[str, Any]], bool]]:
    preview = payload.get("preview")
    if not isinstance(preview, dict):
        return []

    truncated = preview.get("truncated")
    if not isinstance(truncated, dict):
        truncated = {}

    tables: list[tuple[str, list[dict[str, Any]], bool]] = []
    for key, label in EXTRACTION_PREVIEW_TABLES:
        rows = preview.get(key) or []
        if rows:
            tables.append((label, list(rows), bool(truncated.get(key))))
    return tables


def build_entity_summary_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    preview = payload.get("preview")
    if not isinstance(preview, dict):
        return []

    entities = preview.get("entities") or []
    grouped: dict[str, dict[str, Any]] = {}
    chunk_ids_by_entity: dict[str, set[str]] = {}
    confidence_by_entity: dict[str, float] = {}

    for row in entities:
        if not isinstance(row, dict):
            continue
        entity_id = clean_optional_value(row.get("entity_id"))
        if entity_id is None:
            continue
        entity_key = str(entity_id)
        summary = grouped.setdefault(
            entity_key,
            {
                "entity_id": entity_key,
                "canonical_name": str(clean_optional_value(row.get("canonical_name")) or ""),
                "entity_type": str(clean_optional_value(row.get("entity_type")) or ""),
                "mention_count": 0,
                "chunk_count": 0,
                "max_confidence": None,
            },
        )
        summary["mention_count"] += 1

        chunk_id = clean_optional_value(row.get("chunk_id"))
        if chunk_id is not None:
            chunk_ids_by_entity.setdefault(entity_key, set()).add(str(chunk_id))

        confidence = _numeric_confidence(row.get("confidence"))
        if confidence is not None:
            confidence_by_entity[entity_key] = max(confidence_by_entity.get(entity_key, confidence), confidence)

    rows = list(grouped.values())
    for row in rows:
        entity_id = row["entity_id"]
        row["chunk_count"] = len(chunk_ids_by_entity.get(entity_id, set()))
        if entity_id in confidence_by_entity:
            row["max_confidence"] = round(confidence_by_entity[entity_id], 4)

    return sorted(rows, key=lambda row: (-int(row["mention_count"]), str(row["canonical_name"])))


def _numeric_confidence(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def build_extraction_stats_payload(payload: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in payload.items() if key != "preview"}


def build_result_heading(position: int, result: dict[str, Any]) -> str:
    label = clean_optional_value(result.get("title")) or clean_optional_value(result.get("chunk_id")) or "Untitled result"
    return f"{position}. {label}"


def format_page_range(page_start: Any, page_end: Any) -> str | None:
    start = clean_optional_value(page_start)
    end = clean_optional_value(page_end)
    if start is None and end is None:
        return None
    if start is not None and end is not None:
        if str(start) == str(end):
            return str(start)
        return f"{start}-{end}"
    return str(start if start is not None else end)


def format_section(section_title: Any, section_type: Any) -> str | None:
    title = clean_optional_value(section_title)
    section = clean_optional_value(section_type)
    if title and section:
        return f"{title} ({section})"
    if title:
        return str(title)
    if section:
        return str(section)
    return None


def build_source_items(result: dict[str, Any]) -> list[tuple[str, str]]:
    candidates = [
        ("Title", clean_optional_value(result.get("title"))),
        ("Authors", clean_optional_value(result.get("authors"))),
        ("Year", clean_optional_value(result.get("year"))),
        ("Venue", clean_optional_value(result.get("venue"))),
        ("Section", format_section(result.get("section_title"), result.get("section_type"))),
        ("Chunk type", clean_optional_value(result.get("chunk_type"))),
        ("Pages", format_page_range(result.get("page_start"), result.get("page_end"))),
        ("DOI", clean_optional_value(result.get("doi"))),
        ("URL", clean_optional_value(result.get("url"))),
        ("PDF", clean_optional_value(result.get("pdf_path"))),
    ]
    return [(label, str(value)) for label, value in candidates if value is not None]


def post_api_json(api_base_url: str, path: str, payload: dict[str, Any] | None = None, timeout: float = WORKFLOW_TIMEOUT_SECONDS) -> dict[str, Any]:
    import httpx

    endpoint = f"{api_base_url.rstrip('/')}/{path.lstrip('/')}"
    with httpx.Client(timeout=timeout) as client:
        response = client.post(endpoint, json=payload or {})
        response.raise_for_status()
        return response.json()


def fetch_search_results(api_base_url: str, params: dict[str, Any], timeout: float = 120.0) -> dict[str, Any]:
    import httpx

    endpoint = f"{api_base_url.rstrip('/')}/api/search"
    with httpx.Client(timeout=timeout) as client:
        response = client.get(endpoint, params=params)
        response.raise_for_status()
        return response.json()


def format_search_exception(exc: Exception) -> str:
    response = getattr(exc, "response", None)
    if response is not None:
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if isinstance(payload, dict):
            detail = clean_optional_value(payload.get("detail"))
            if detail is not None:
                return str(detail)
    return str(exc)


def render_source_items(st, result: dict[str, Any]) -> None:
    source_items = build_source_items(result)
    if not source_items:
        return

    st.markdown("**Source**")
    for label, value in source_items:
        if label == "URL":
            st.markdown(f"**{label}:** [{value}]({value})")
        elif label == "PDF":
            st.markdown(f"**{label}:**")
            st.code(value, language="text")
        else:
            st.markdown(f"**{label}:** {value}")


def render_result(st, position: int, result: dict[str, Any]) -> None:
    with st.container(border=True):
        heading_col, score_col = st.columns([4, 1])
        with heading_col:
            st.markdown(f"### {build_result_heading(position, result)}")
        with score_col:
            score = clean_optional_value(result.get("score"))
            if score is not None:
                try:
                    st.metric("Score", f"{float(score):.4f}")
                except (TypeError, ValueError):
                    st.metric("Score", str(score))

        text = clean_optional_value(result.get("text"))
        if text:
            st.write(text)

        id_col, paper_col = st.columns(2)
        with id_col:
            chunk_id = clean_optional_value(result.get("chunk_id"))
            if chunk_id:
                st.markdown("**chunk_id**")
                st.code(str(chunk_id), language="text")
        with paper_col:
            paper_id = clean_optional_value(result.get("paper_id"))
            if paper_id:
                st.markdown("**paper_id**")
                st.code(str(paper_id), language="text")

        render_source_items(st, result)


def render_search_response(st, payload: dict[str, Any]) -> None:
    total = int(payload.get("total") or 0)
    mode = payload.get("mode") or "hybrid"
    results = payload.get("results") or []

    summary_col, mode_col = st.columns([3, 1])
    with summary_col:
        st.subheader(f"{total} results")
    with mode_col:
        st.caption(f"mode: {mode}")

    if payload.get("degraded"):
        errors = payload.get("errors") or []
        st.warning("; ".join(str(error) for error in errors) or "Search degraded")

    if not results:
        st.info("No results")
        return

    for position, result in enumerate(results, start=1):
        render_result(st, position, result)


def render_workflow_response(st, title: str, payload: dict[str, Any]) -> None:
    status = str(payload.get("status") or "success")
    if status in {"failed", "partial_failure"}:
        st.warning(f"{title}: {status}")
    elif status in {"skipped", "exists"}:
        st.info(f"{title}: {status}")
    else:
        st.success(f"{title}: {status}")
    st.json(payload)


def render_extraction_response(st, title: str, payload: dict[str, Any]) -> None:
    render_workflow_response(st, title, build_extraction_stats_payload(payload))
    tables = build_extraction_preview_tables(payload)
    summary_rows = build_entity_summary_rows(payload)
    if not tables and not summary_rows:
        return

    if summary_rows:
        st.subheader("Entities Summary")
        st.dataframe(summary_rows, use_container_width=True)

    st.subheader("Extracted Data")
    for label, rows, truncated in tables:
        st.markdown(f"**{label}**")
        st.dataframe(rows, use_container_width=True)
        if truncated:
            st.caption(f"{label}: preview limited to {len(rows)} rows")


def render_search_page(st, api_base_url: str) -> None:
    mode_col, topk_col = st.columns([2, 1])
    with mode_col:
        mode = st.radio("Mode", SEARCH_MODES, index=2, horizontal=True)
    with topk_col:
        top_k = st.slider("Top K", min_value=1, max_value=50, value=10, step=1)

    with st.expander("Filters", expanded=False):
        year_enabled = st.checkbox("Year range", value=False)
        if year_enabled:
            year_col1, year_col2 = st.columns(2)
            with year_col1:
                year_from = st.number_input("From", min_value=1800, max_value=2100, value=2020, step=1)
            with year_col2:
                year_to = st.number_input("To", min_value=1800, max_value=2100, value=2026, step=1)
        else:
            year_from = None
            year_to = None

        venue = st.text_input("Venue")
        section_type = st.selectbox("Section type", SECTION_TYPE_OPTIONS, format_func=lambda value: "Any" if not value else value)
        chunk_type = st.selectbox("Chunk type", CHUNK_TYPE_OPTIONS, format_func=lambda value: "Any" if not value else value)
        paper_id = st.text_input("paper_id")
        source_paper_id = st.text_input("source_paper_id")

    with st.form("search_form"):
        query = st.text_input("Search", placeholder="quality control")
        submitted = st.form_submit_button("Search", type="primary", use_container_width=True)

    if not submitted:
        return

    if not query.strip():
        st.warning("Enter a query")
        return

    filters = {
        "year_from": year_from,
        "year_to": year_to,
        "venue": venue,
        "section_type": section_type,
        "chunk_type": chunk_type,
        "paper_id": paper_id,
        "source_paper_id": source_paper_id,
    }
    params = build_search_params(query=query, mode=mode, top_k=top_k, filters=filters)

    try:
        with st.spinner("Searching"):
            payload = fetch_search_results(api_base_url=api_base_url, params=params)
    except Exception as exc:
        st.error(f"Search failed: {format_search_exception(exc)}")
        return

    render_search_response(st, payload)


def render_parse_documents_page(st, api_base_url: str) -> None:
    sync_col, parse_col = st.columns(2)
    with sync_col:
        with st.container(border=True):
            st.subheader("Sync Papers")
            with st.form("paper_sync_form"):
                limit = st.number_input("Limit", min_value=1, max_value=10000, value=100, step=10)
                only_with_pdf = st.checkbox("Only with PDF", value=True)
                new_only = st.checkbox(
                    "Only new",
                    value=DEFAULT_PAPER_SYNC_NEW_ONLY,
                    help="Skip source_paper_id values that already exist in literature_kb_papers.",
                )
                dry_run = st.checkbox("Dry run", value=DEFAULT_PAPER_SYNC_DRY_RUN, help="Preview source rows without writing to literature_kb_papers.")
                submitted = st.form_submit_button("Sync", type="primary", use_container_width=True)
            if submitted:
                payload = build_paper_sync_payload(
                    limit=int(limit),
                    only_with_pdf=only_with_pdf,
                    dry_run=dry_run,
                    new_only=new_only,
                )
                try:
                    with st.spinner("Syncing"):
                        response = post_api_json(api_base_url, "/api/papers/sync", payload)
                except Exception as exc:
                    st.error(f"Sync failed: {format_search_exception(exc)}")
                else:
                    render_workflow_response(st, "Sync Papers", response)

    with parse_col:
        with st.container(border=True):
            st.subheader("Parse PDF")
            with st.form("parse_form"):
                paper_id = st.text_input("paper_id", key="parse_paper_id")
                force = st.checkbox("Force", value=False)
                submitted = st.form_submit_button("Parse", type="primary", use_container_width=True)
            if submitted:
                cleaned_paper_id = str(paper_id).strip()
                if not cleaned_paper_id:
                    st.warning("Enter paper_id")
                else:
                    payload = build_parse_payload(force=force)
                    try:
                        with st.spinner("Parsing"):
                            response = post_api_json(api_base_url, f"/api/parse/{cleaned_paper_id}", payload)
                    except Exception as exc:
                        st.error(f"Parse failed: {format_search_exception(exc)}")
                    else:
                        render_workflow_response(st, "Parse PDF", response)

    chunk_col, index_col = st.columns(2)
    with chunk_col:
        with st.container(border=True):
            st.subheader("Build Chunks")
            with st.form("chunk_form"):
                paper_id = st.text_input("paper_id", key="chunk_paper_id")
                submitted = st.form_submit_button("Build", type="primary", use_container_width=True)
            if submitted:
                cleaned_paper_id = str(paper_id).strip()
                if not cleaned_paper_id:
                    st.warning("Enter paper_id")
                else:
                    try:
                        with st.spinner("Building"):
                            response = post_api_json(api_base_url, f"/api/chunks/{cleaned_paper_id}/build", {})
                    except Exception as exc:
                        st.error(f"Build failed: {format_search_exception(exc)}")
                    else:
                        render_workflow_response(st, "Build Chunks", response)

    with index_col:
        with st.container(border=True):
            st.subheader("Index")
            with st.form("index_init_form"):
                index_name = st.text_input("Index name", key="index_init_name")
                submitted = st.form_submit_button("Initialize", type="primary", use_container_width=True)
            if submitted:
                payload = build_index_init_payload(index_name)
                try:
                    with st.spinner("Initializing"):
                        response = post_api_json(api_base_url, "/api/index/init", payload)
                except Exception as exc:
                    st.error(f"Initialize failed: {format_search_exception(exc)}")
                else:
                    render_workflow_response(st, "Initialize Index", response)

            with st.form("index_sync_form"):
                sync_limit = st.number_input("Sync limit", min_value=1, max_value=10000, value=100, step=10)
                sync_index_name = st.text_input("Index name", key="index_sync_name")
                reindex = st.checkbox("Reindex", value=False)
                submitted = st.form_submit_button("Sync Index", type="primary", use_container_width=True)
            if submitted:
                payload = build_index_sync_payload(limit=int(sync_limit), reindex=reindex, index=sync_index_name)
                try:
                    with st.spinner("Indexing"):
                        response = post_api_json(api_base_url, "/api/index/sync", payload)
                except Exception as exc:
                    st.error(f"Index sync failed: {format_search_exception(exc)}")
                else:
                    render_workflow_response(st, "Sync Index", response)


def render_extraction_page(st, api_base_url: str) -> None:
    extraction_col, latent_col = st.columns(2)

    with extraction_col:
        with st.container(border=True):
            st.subheader("Entity / Unit Extraction")
            with st.form("extraction_form"):
                stage = st.selectbox("Stage", EXTRACTION_STAGE_OPTIONS, index=2, format_func=format_extraction_stage)
                limit = st.number_input("Chunk limit", min_value=1, max_value=10000, value=10, step=10)
                paper_id = st.text_input("paper_id", key="extraction_paper_id")
                dry_run = st.checkbox(
                    "Dry run",
                    value=DEFAULT_EXTRACTION_DRY_RUN,
                    help="Preview counts without writing extraction tables.",
                )
                reprocess = st.checkbox("Reprocess", value=False)
                submitted = st.form_submit_button("Run Extraction", type="primary", use_container_width=True)
            if submitted:
                payload = build_extraction_payload(
                    stage=stage,
                    limit=int(limit),
                    paper_id=paper_id,
                    dry_run=dry_run,
                    reprocess=reprocess,
                )
                try:
                    with st.spinner("Extracting"):
                        response = post_api_json(api_base_url, "/api/extraction/run", payload)
                except Exception as exc:
                    st.error(f"Extraction failed: {format_search_exception(exc)}")
                else:
                    render_extraction_response(st, "Extraction", response)

    with latent_col:
        with st.container(border=True):
            st.subheader("Latent Concepts")
            with st.form("latent_discovery_form"):
                limit = st.number_input("Knowledge unit limit", min_value=1, max_value=100000, value=100, step=50)
                dry_run = st.checkbox(
                    "Dry run",
                    value=DEFAULT_EXTRACTION_DRY_RUN,
                    key="latent_dry_run",
                    help="Preview candidate concepts without writing latent tables.",
                )
                submitted = st.form_submit_button("Discover", type="primary", use_container_width=True)
            if submitted:
                payload = build_latent_discovery_payload(limit=int(limit), dry_run=dry_run)
                try:
                    with st.spinner("Discovering"):
                        response = post_api_json(api_base_url, "/api/extraction/latent", payload)
                except Exception as exc:
                    st.error(f"Latent discovery failed: {format_search_exception(exc)}")
                else:
                    render_extraction_response(st, "Latent Concepts", response)


def main() -> None:
    import streamlit as st

    st.set_page_config(page_title="Literature KB", layout="wide")
    st.title("Literature KB")

    with st.sidebar:
        api_base_url = st.text_input("API URL", value=DEFAULT_API_BASE_URL)

    search_tab, parse_tab, extraction_tab = st.tabs(["Search", "Parse Documents", "Extraction"])
    with search_tab:
        render_search_page(st, api_base_url)
    with parse_tab:
        render_parse_documents_page(st, api_base_url)
    with extraction_tab:
        render_extraction_page(st, api_base_url)


if __name__ == "__main__":
    main()
