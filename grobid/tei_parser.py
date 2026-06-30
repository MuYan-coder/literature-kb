from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import re
from typing import Iterable

from lxml import etree
from sqlalchemy import text

from app.schemas.parsed import (
    ParsedAuthor,
    ParsedDocument,
    ParsedFigure,
    ParsedParagraph,
    ParsedReference,
    ParsedSection,
    ParsedTable,
)
from db.models import validate_table_prefix
from grobid.section_normalizer import normalize_section_type


TEI_NS = "http://www.tei-c.org/ns/1.0"
XML_NS = "http://www.w3.org/XML/1998/namespace"
NS = {"tei": TEI_NS}


@dataclass(frozen=True)
class ParsedWriteSummary:
    authors: int
    sections: int
    paragraphs: int
    figures: int
    tables: int
    references: int


class GrobidTEIParser:
    def parse(self, paper_id: str, tei_path: str | Path) -> ParsedDocument:
        path = Path(tei_path)
        tree = etree.parse(str(path))
        root = tree.getroot()
        return ParsedDocument(
            paper_id=paper_id,
            title=self.extract_title(root),
            abstract=self.extract_abstract(root),
            authors=self.extract_authors(root),
            sections=self.extract_sections(root),
            figures=self.extract_figures(root),
            tables=self.extract_tables(root),
            references=self.extract_references(root),
            tei_path=str(path),
        )

    def extract_title(self, root) -> str | None:
        return first_text(
            root,
            [
                ".//tei:titleStmt/tei:title[@type='main']",
                ".//tei:titleStmt/tei:title",
                ".//tei:sourceDesc/tei:biblStruct/tei:analytic/tei:title[@type='main']",
            ],
        )

    def extract_abstract(self, root) -> str | None:
        return first_text(root, [".//tei:profileDesc/tei:abstract"])

    def extract_authors(self, root) -> list[ParsedAuthor]:
        author_elements = root.xpath(".//tei:sourceDesc/tei:biblStruct/tei:analytic/tei:author", namespaces=NS)
        if not author_elements:
            author_elements = root.xpath(".//tei:fileDesc//tei:author", namespaces=NS)
        authors: list[ParsedAuthor] = []
        for element in author_elements:
            parsed = parse_author(element, len(authors) + 1)
            if parsed.full_name or parsed.email:
                authors.append(parsed)
        return authors

    def extract_sections(self, root) -> list[ParsedSection]:
        sections: list[ParsedSection] = []
        div_elements = root.xpath(".//tei:text/tei:body//tei:div", namespaces=NS)
        paragraph_order = 1
        for div in div_elements:
            head = first_child_text(div, "tei:head")
            coords = first_coords(div, [".", "tei:head"])
            page_start, page_end = page_range_from_coords(coords)
            paragraphs: list[ParsedParagraph] = []
            paragraph_elements = div.xpath("./tei:p", namespaces=NS)
            if not paragraph_elements:
                paragraph_elements = div.xpath(".//tei:p", namespaces=NS)
            for paragraph in paragraph_elements:
                paragraph_text = normalize_text(paragraph)
                if not paragraph_text:
                    continue
                paragraph_coords = paragraph.get("coords")
                p_start, p_end = page_range_from_coords(paragraph_coords)
                paragraphs.append(
                    ParsedParagraph(
                        paragraph_order=paragraph_order,
                        text=paragraph_text,
                        page_start=p_start,
                        page_end=p_end,
                        coordinates=paragraph_coords,
                        raw_xml=xml_string(paragraph),
                    )
                )
                paragraph_order += 1
            if head or paragraphs:
                sections.append(
                    ParsedSection(
                        section_order=len(sections) + 1,
                        section_title=head,
                        section_type=normalize_section_type(head),
                        parent_section_index=None,
                        page_start=page_start,
                        page_end=page_end,
                        coordinates=coords,
                        paragraphs=paragraphs,
                    )
                )
        return sections

    def extract_figures(self, root) -> list[ParsedFigure]:
        figures: list[ParsedFigure] = []
        for element in root.xpath(".//tei:text/tei:body//tei:figure[not(@type='table')]", namespaces=NS):
            coords = element.get("coords")
            page_start, page_end = page_range_from_coords(coords)
            figures.append(
                ParsedFigure(
                    label=first_child_text(element, "tei:label"),
                    caption=first_child_text(element, "tei:figDesc") or first_child_text(element, "tei:head"),
                    figure_type=element.get("type") or "figure",
                    page_start=page_start,
                    page_end=page_end,
                    coordinates=coords,
                    raw_xml=xml_string(element),
                )
            )
        return figures

    def extract_tables(self, root) -> list[ParsedTable]:
        tables: list[ParsedTable] = []
        for element in root.xpath(".//tei:text/tei:body//tei:figure[@type='table']", namespaces=NS):
            coords = element.get("coords")
            page_start, page_end = page_range_from_coords(coords)
            tables.append(
                ParsedTable(
                    label=first_child_text(element, "tei:label"),
                    caption=first_child_text(element, "tei:figDesc") or first_child_text(element, "tei:head"),
                    table_text=table_text(element),
                    page_start=page_start,
                    page_end=page_end,
                    coordinates=coords,
                    raw_xml=xml_string(element),
                )
            )
        return tables

    def extract_references(self, root) -> list[ParsedReference]:
        references: list[ParsedReference] = []
        for element in root.xpath(".//tei:listBibl/tei:biblStruct", namespaces=NS):
            coords = element.get("coords")
            references.append(
                ParsedReference(
                    ref_order=len(references) + 1,
                    title=first_text(element, ["tei:analytic/tei:title[@type='main']", "tei:analytic/tei:title"]),
                    authors="; ".join(filter(None, [parse_author_name(author) for author in element.xpath("tei:analytic/tei:author", namespaces=NS)])) or None,
                    venue=first_text(element, ["tei:monogr/tei:title[@level='j']", "tei:monogr/tei:title"]),
                    year=extract_year(element),
                    doi=extract_doi(element),
                    raw_citation=first_text(element, ["tei:note[@type='raw_reference']"]) or normalize_text(element),
                    raw_xml=xml_string(element),
                )
            )
        return references


def parse_author(element, author_order: int | None = None) -> ParsedAuthor:
    pers_name = first_xpath(element, ["tei:persName", ".//tei:persName"])
    forename = first_text(element, ["tei:persName/tei:forename", ".//tei:persName/tei:forename"])
    forenames = [normalize_text(item) for item in element.xpath(".//tei:persName/tei:forename", namespaces=NS)]
    joined_forename = " ".join(item for item in forenames if item) or forename
    surname = first_text(element, ["tei:persName/tei:surname", ".//tei:persName/tei:surname"])
    structured_name = " ".join(part for part in [joined_forename, surname] if part) or None
    full_name = structured_name or (normalize_text(pers_name) if pers_name is not None else None)
    affiliation = first_text(
        element,
        [
            ".//tei:affiliation/tei:orgName[@type='institution']",
            ".//tei:affiliation/tei:note[@type='raw_affiliation']",
            ".//tei:affiliation/tei:orgName",
            ".//tei:affiliation",
        ],
    )
    return ParsedAuthor(
        author_order=author_order,
        full_name=full_name,
        forename=joined_forename,
        surname=surname,
        affiliation=affiliation,
        email=first_text(element, ["tei:email", ".//tei:email"]),
        raw_xml=xml_string(element),
    )


def parse_author_name(element) -> str | None:
    parsed = parse_author(element)
    return parsed.full_name


def write_parsed_document(connection, table_prefix: str, doc: ParsedDocument) -> ParsedWriteSummary:
    validate_table_prefix(table_prefix)
    table = lambda suffix: f"{table_prefix}{suffix}"
    for suffix in ("grobid_authors", "paragraphs", "sections", "figures", "tables", "references"):
        connection.execute(text(f"DELETE FROM {table(suffix)} WHERE paper_id = :paper_id"), {"paper_id": doc.paper_id})

    created_at = datetime.now()
    for index, author in enumerate(doc.authors, start=1):
        connection.execute(
            text(
                f"""
INSERT INTO {table('grobid_authors')} (
    author_id, paper_id, author_order, full_name, forename, surname, affiliation, email, raw_xml, created_at
) VALUES (
    :author_id, :paper_id, :author_order, :full_name, :forename, :surname, :affiliation, :email, :raw_xml, :created_at
)
""".strip()
            ),
            {
                "author_id": record_id("A", doc.paper_id, index),
                "paper_id": doc.paper_id,
                "author_order": author.author_order,
                "full_name": author.full_name,
                "forename": author.forename,
                "surname": author.surname,
                "affiliation": author.affiliation,
                "email": author.email,
                "raw_xml": author.raw_xml,
                "created_at": created_at,
            },
        )

    paragraph_count = 0
    for section_index, section in enumerate(doc.sections, start=1):
        section_id = record_id("S", doc.paper_id, section_index)
        connection.execute(
            text(
                f"""
INSERT INTO {table('sections')} (
    section_id, paper_id, section_order, section_title, section_type, parent_section_id, page_start, page_end, coordinates, created_at
) VALUES (
    :section_id, :paper_id, :section_order, :section_title, :section_type, :parent_section_id, :page_start, :page_end, :coordinates, :created_at
)
""".strip()
            ),
            {
                "section_id": section_id,
                "paper_id": doc.paper_id,
                "section_order": section.section_order,
                "section_title": section.section_title,
                "section_type": section.section_type,
                "parent_section_id": record_id("S", doc.paper_id, section.parent_section_index) if section.parent_section_index else None,
                "page_start": section.page_start,
                "page_end": section.page_end,
                "coordinates": section.coordinates,
                "created_at": created_at,
            },
        )
        for paragraph in section.paragraphs:
            paragraph_count += 1
            connection.execute(
                text(
                    f"""
INSERT INTO {table('paragraphs')} (
    paragraph_id, paper_id, section_id, paragraph_order, text, page_start, page_end, coordinates, raw_xml, created_at
) VALUES (
    :paragraph_id, :paper_id, :section_id, :paragraph_order, :text, :page_start, :page_end, :coordinates, :raw_xml, :created_at
)
""".strip()
                ),
                {
                    "paragraph_id": record_id("P", doc.paper_id, paragraph_count),
                    "paper_id": doc.paper_id,
                    "section_id": section_id,
                    "paragraph_order": paragraph.paragraph_order,
                    "text": paragraph.text,
                    "page_start": paragraph.page_start,
                    "page_end": paragraph.page_end,
                    "coordinates": paragraph.coordinates,
                    "raw_xml": paragraph.raw_xml,
                    "created_at": created_at,
                },
            )

    for index, figure in enumerate(doc.figures, start=1):
        connection.execute(
            text(
                f"""
INSERT INTO {table('figures')} (
    figure_id, paper_id, label, caption, figure_type, page_start, page_end, coordinates, raw_xml, created_at
) VALUES (
    :figure_id, :paper_id, :label, :caption, :figure_type, :page_start, :page_end, :coordinates, :raw_xml, :created_at
)
""".strip()
            ),
            {"figure_id": record_id("F", doc.paper_id, index), "paper_id": doc.paper_id, **figure.model_dump(), "created_at": created_at},
        )

    for index, parsed_table in enumerate(doc.tables, start=1):
        connection.execute(
            text(
                f"""
INSERT INTO {table('tables')} (
    table_id, paper_id, label, caption, table_text, page_start, page_end, coordinates, raw_xml, created_at
) VALUES (
    :table_id, :paper_id, :label, :caption, :table_text, :page_start, :page_end, :coordinates, :raw_xml, :created_at
)
""".strip()
            ),
            {"table_id": record_id("T", doc.paper_id, index), "paper_id": doc.paper_id, **parsed_table.model_dump(), "created_at": created_at},
        )

    for index, reference in enumerate(doc.references, start=1):
        connection.execute(
            text(
                f"""
INSERT INTO {table('references')} (
    reference_id, paper_id, ref_order, title, authors, venue, year, doi, raw_citation, raw_xml, created_at
) VALUES (
    :reference_id, :paper_id, :ref_order, :title, :authors, :venue, :year, :doi, :raw_citation, :raw_xml, :created_at
)
""".strip()
            ),
            {"reference_id": record_id("R", doc.paper_id, index), "paper_id": doc.paper_id, **reference.model_dump(), "created_at": created_at},
        )

    return ParsedWriteSummary(
        authors=len(doc.authors),
        sections=len(doc.sections),
        paragraphs=paragraph_count,
        figures=len(doc.figures),
        tables=len(doc.tables),
        references=len(doc.references),
    )


def first_xpath(element, expressions: Iterable[str]):
    for expression in expressions:
        result = element.xpath(expression, namespaces=NS)
        if result:
            return result[0]
    return None


def first_text(element, expressions: Iterable[str]) -> str | None:
    node = first_xpath(element, expressions)
    return normalize_text(node) if node is not None else None


def first_child_text(element, expression: str) -> str | None:
    result = element.xpath(expression, namespaces=NS)
    if not result:
        return None
    return normalize_text(result[0])


def first_coords(element, expressions: Iterable[str]) -> str | None:
    for expression in expressions:
        if expression == ".":
            coords = element.get("coords")
            if coords:
                return coords
            continue
        result = element.xpath(expression, namespaces=NS)
        for node in result:
            coords = node.get("coords")
            if coords:
                return coords
    return None


def page_range_from_coords(coords: str | None) -> tuple[int | None, int | None]:
    if not coords:
        return None, None
    pages: list[int] = []
    for block in coords.split(";"):
        first = block.split(",", 1)[0].strip()
        try:
            pages.append(int(float(first)))
        except ValueError:
            continue
    if not pages:
        return None, None
    return min(pages), max(pages)

def table_text(element) -> str | None:
    table = first_xpath(element, ["tei:table"])
    if table is None:
        return None
    rows: list[str] = []
    row_elements = table.xpath(".//tei:row", namespaces=NS)
    if not row_elements:
        return normalize_text(table)
    for row in row_elements:
        cells = [normalize_text(cell) for cell in row.xpath("./tei:cell", namespaces=NS)]
        row_text = " ".join(cell for cell in cells if cell)
        if row_text:
            rows.append(row_text)
    return " | ".join(rows) or normalize_text(table)

def extract_year(element) -> int | None:
    date_element = first_xpath(element, ["tei:monogr/tei:imprint/tei:date", ".//tei:date"])
    if date_element is not None:
        for value in (date_element.get("when"), normalize_text(date_element)):
            year = parse_year(value)
            if year is not None:
                return year
    return None


def parse_year(value: str | None) -> int | None:
    if not value:
        return None
    match = re.search(r"(\d{4})", value)
    return int(match.group(1)) if match else None


def extract_doi(element) -> str | None:
    for idno in element.xpath(".//tei:idno", namespaces=NS):
        if (idno.get("type") or "").casefold() == "doi":
            return normalize_text(idno)
    return None


def normalize_text(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        text_value = value
    else:
        text_value = "".join(value.itertext())
    text_value = re.sub(r"\s+", " ", text_value).strip()
    return text_value or None


def xml_string(element) -> str:
    return etree.tostring(element, encoding="unicode")


def record_id(prefix: str, paper_id: str, index: int | None) -> str:
    safe_paper_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", paper_id.strip()) or "paper"
    raw = f"{prefix}-{safe_paper_id}-{index or 0}"
    if len(raw) <= 64:
        return raw
    import hashlib

    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}-{safe_paper_id[:48]}-{digest}"


def coordinates_to_json(coords: str | None) -> str | None:
    if not coords:
        return None
    return json.dumps(coords.split(";"), ensure_ascii=False)


