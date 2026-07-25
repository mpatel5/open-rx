"""Parse and detect guideline sections from extracted text."""

from __future__ import annotations

import re
from typing import Any

from backend.services.knowledge.ingestion.versions import GUIDELINE_SECTION_PARSER_VERSION

_MARKDOWN_HEADING_RE = re.compile(r"^##\s+(.+)$")
_NUMBERED_HEADING_RE = re.compile(
    r"^(?P<number>\d+(?:\.\d+)*)\s+(?P<title>[A-Z][^\n]{2,200})$"
)


def section_key_from_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")


def parse_guideline_sections(raw_text: str) -> tuple[dict[str, str], dict[str, list[str]]]:
    """Parse ``##`` markdown headings or numbered guideline headings into section maps."""
    section_text: dict[str, str] = {}
    section_hierarchy: dict[str, list[str]] = {}
    current_key = "document"
    current_lines: list[str] = []
    hierarchy_stack: list[str] = []

    def flush() -> None:
        nonlocal current_lines
        body = _normalize_span("\n".join(current_lines))
        if body:
            section_text[current_key] = body
            section_hierarchy[current_key] = list(hierarchy_stack)
        current_lines = []

    for line in raw_text.splitlines():
        stripped = line.strip()
        markdown = _MARKDOWN_HEADING_RE.match(stripped)
        numbered = None if markdown else _NUMBERED_HEADING_RE.match(stripped)
        if markdown or numbered:
            flush()
            if markdown:
                title = markdown.group(1).strip()
            else:
                assert numbered is not None
                title = f"{numbered.group('number')} {numbered.group('title').strip()}"
            current_key = section_key_from_title(title)
            hierarchy_stack = [title]
            continue
        if stripped:
            current_lines.append(stripped)
    flush()
    return section_text, section_hierarchy


def build_sections_json(
    raw_text: str,
    *,
    section_text: dict[str, str] | None = None,
    section_hierarchy: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    """Serialize detected sections for governed evidence packages."""
    if section_text is None or section_hierarchy is None:
        section_text, section_hierarchy = parse_guideline_sections(raw_text)

    line_offsets: dict[str, int] = {}
    cursor = 0
    for line in raw_text.splitlines(keepends=True):
        heading = _MARKDOWN_HEADING_RE.match(line.strip())
        numbered = None if heading else _NUMBERED_HEADING_RE.match(line.strip())
        if heading or numbered:
            if heading:
                title = heading.group(1).strip()
            else:
                assert numbered is not None
                title = f"{numbered.group('number')} {numbered.group('title').strip()}"
            line_offsets[section_key_from_title(title)] = cursor
        cursor += len(line)

    sections: list[dict[str, Any]] = []
    for section_key, body in section_text.items():
        if section_key == "document":
            continue
        hierarchy = section_hierarchy.get(section_key) or []
        title = hierarchy[-1] if hierarchy else section_key
        sections.append(
            {
                "sectionKey": section_key,
                "title": title,
                "hierarchy": hierarchy,
                "charCount": len(body),
                "lineStart": line_offsets.get(section_key),
            }
        )
    return {
        "parserVersion": GUIDELINE_SECTION_PARSER_VERSION,
        "sectionCount": len(sections),
        "sections": sections,
    }


def _normalize_span(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()
