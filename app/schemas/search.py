from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


SearchMode = Literal["keyword", "vector", "hybrid"]


class SearchResult(BaseModel):
    chunk_id: str | None = None
    paper_id: str | int | None = None
    source_paper_id: str | int | None = None
    title: str | None = None
    authors: str | None = None
    year: int | None = None
    venue: str | None = None
    section_title: str | None = None
    section_type: str | None = None
    chunk_type: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    text: str | None = None
    score: float | None = None
    doi: str | None = None
    url: str | None = None
    pdf_path: str | None = None


class SearchResponse(BaseModel):
    query: str
    mode: SearchMode
    total: int = Field(ge=0)
    results: list[SearchResult] = Field(default_factory=list)
    degraded: bool = False
    errors: list[str] = Field(default_factory=list)
