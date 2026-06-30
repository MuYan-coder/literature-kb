from __future__ import annotations

import re


SECTION_TYPE_KEYWORDS = {
    "abstract": ["abstract"],
    "introduction": ["introduction", "background"],
    "related_work": ["related work", "literature review"],
    "methods": ["method", "methods", "materials and methods", "experimental", "experiment", "methodology"],
    "results_discussion": ["results and discussion", "result and discussion"],
    "results": ["results", "result"],
    "discussion": ["discussion"],
    "conclusion": ["conclusion", "conclusions"],
    "future_work": ["future work", "future directions"],
    "acknowledgements": ["acknowledgement", "acknowledgements", "acknowledgment", "acknowledgments"],
    "references": ["references", "bibliography"],
    "supporting_information": ["supporting information", "associated content"],
}


def normalize_section_type(section_title: str | None) -> str:
    if not section_title:
        return "unknown"
    normalized = normalize_heading(section_title)
    if not normalized:
        return "unknown"
    for section_type, keywords in SECTION_TYPE_KEYWORDS.items():
        for keyword in keywords:
            if keyword in normalized:
                return section_type
    return "other"


def normalize_heading(value: str) -> str:
    text = value.casefold()
    text = re.sub(r"^\s*(?:\d+|[ivx]+)\s*(?:[.)-]\s+|\s+)", "", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()

