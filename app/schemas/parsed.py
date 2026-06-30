from __future__ import annotations

from pydantic import BaseModel, Field


class ParsedAuthor(BaseModel):
    author_order: int | None = None
    full_name: str | None = None
    forename: str | None = None
    surname: str | None = None
    affiliation: str | None = None
    email: str | None = None
    raw_xml: str | None = None


class ParsedParagraph(BaseModel):
    paragraph_id: str | None = None
    paragraph_order: int
    text: str
    page_start: int | None = None
    page_end: int | None = None
    coordinates: str | None = None
    raw_xml: str | None = None


class ParsedSection(BaseModel):
    section_id: str | None = None
    section_order: int
    section_title: str | None = None
    section_type: str | None = None
    parent_section_index: int | None = None
    page_start: int | None = None
    page_end: int | None = None
    coordinates: str | None = None
    paragraphs: list[ParsedParagraph] = Field(default_factory=list)


class ParsedFigure(BaseModel):
    label: str | None = None
    caption: str | None = None
    figure_type: str = "figure"
    page_start: int | None = None
    page_end: int | None = None
    coordinates: str | None = None
    raw_xml: str | None = None


class ParsedTable(BaseModel):
    label: str | None = None
    caption: str | None = None
    table_text: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    coordinates: str | None = None
    raw_xml: str | None = None


class ParsedReference(BaseModel):
    ref_order: int | None = None
    title: str | None = None
    authors: str | None = None
    venue: str | None = None
    year: int | None = None
    doi: str | None = None
    raw_citation: str | None = None
    raw_xml: str | None = None


class ParsedDocument(BaseModel):
    paper_id: str
    title: str | None = None
    abstract: str | None = None
    authors: list[ParsedAuthor] = Field(default_factory=list)
    sections: list[ParsedSection] = Field(default_factory=list)
    figures: list[ParsedFigure] = Field(default_factory=list)
    tables: list[ParsedTable] = Field(default_factory=list)
    references: list[ParsedReference] = Field(default_factory=list)
    tei_path: str


