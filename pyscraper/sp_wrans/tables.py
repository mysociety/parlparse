"""
Table detection, formatting, and HTML table cleanup for SP written questions.

Handles:
- Detecting tabular data in newline-delimited text (column count heuristics)
- Converting flat lines into HTML ``<table>`` markup
- Cleaning malformed HTML tables from the API via lxml
- Splitting mixed text into table / non-table segments
"""

from __future__ import annotations

import re
from typing import Literal, NamedTuple
from xml.sax.saxutils import escape

import lxml.html
from lxml import etree
from mysoc_validator.models.xml_base import MixedContentHolder

from .cleanup import plain_content


class TextSegment(NamedTuple):
    """
    A segment of text extracted from API answer/question markup.
    """

    kind: Literal["text", "html_table"]
    content: str


# Matches "Table A:", "Table 1:", "Table:", "Table A1:" etc. as a standalone line
TABLE_HEADER_RE = re.compile(r"^Table\s*\w*\s*:$", re.IGNORECASE)

# Lines that terminate a table block
TABLE_TERMINATOR_RE = re.compile(
    r"^(Notes?:|Sources?:|Table\s+\w+\s*:|N\.?B\.?:?\s)", re.IGNORECASE
)


def is_data_value(s: str) -> bool:
    """
    Check if a string looks like a numeric / data cell value.
    """
    s = s.strip()
    if not s:
        return False
    # Common data values: numbers (with commas/decimals), percentages, currency,
    # dashes, asterisks, n/a
    if s in ("-", "*", "N/A", "n/a", "\u2014", "\u2013"):
        return True
    return bool(re.fullmatch(r"[£$€]?\s*[\d,]+(\.\d+)?\s*%?", s))


def detect_table_columns(lines: list[str]) -> int | None:
    """
    Given non-empty lines of potential table data, detect the number of columns
    by trying divisors and scoring how well data cells match numeric patterns.
    Returns the best column count (2–10), or None if no good fit.
    """
    n = len(lines)
    if n < 4:
        return None

    best_score = 0.0
    best_cols = None

    for cols in range(2, min(11, n)):
        if n % cols != 0:
            continue
        rows = n // cols
        if rows < 2:
            continue

        cells = [value for i, value in enumerate(lines[cols:]) if i % cols]
        score = sum(map(is_data_value, cells)) / len(cells)
        if score > best_score:
            best_score = score
            best_cols = cols

    return best_cols if best_score >= 0.5 else None


def lines_to_html_table(lines: list[str], cols: int) -> str:
    """
    Convert flat lines into an HTML table string (rows of ``cols`` cells).
    """
    rows = len(lines) // cols

    parts = ["<tr>"]
    for c in range(cols):
        parts.append(f"<th>{escape(lines[c])}</th>")
    parts.append("</tr>")

    for r in range(1, rows):
        parts.append("<tr>")
        for c in range(cols):
            parts.append(f"<td>{escape(lines[r * cols + c])}</td>")
        parts.append("</tr>")

    return "".join(parts)


TABLE_TAGS = {
    "table",
    "tr",
    "td",
    "th",
    "thead",
    "tbody",
    "tfoot",
    "caption",
    "col",
    "colgroup",
}


def clean_html_table(html: str) -> MixedContentHolder:
    """
    Parse malformed HTML and retain table structure and plain cell text.
    SpeechItem supplies the outer table tag.
    """
    html = re.sub(r"<!\[(?:if [^\]]*|endif)\]>", "", html, flags=re.IGNORECASE)
    try:
        doc = lxml.html.fromstring(html)
    except (etree.ParserError, ValueError):
        return plain_content(re.sub(r"<[^>]+>", " ", html))

    table = doc if doc.tag == "table" else doc.find(".//table")
    if table is None:
        return plain_content(doc.text_content())

    for element in list(table.iter()):
        if not isinstance(element.tag, str):
            element.drop_tree()
        elif element.tag in TABLE_TAGS:
            element.attrib.clear()
        else:
            element.drop_tag()

    plain = " ".join(" ".join(table.itertext()).split())
    xml = etree.tostring(table, encoding="unicode", with_tail=False)
    inner = (
        xml.removeprefix("<table>").removesuffix("</table>")
        if xml != "<table/>"
        else ""
    )
    return MixedContentHolder(text=plain, raw=inner)


def extract_html_tables(text: str) -> list[TextSegment]:
    """
    Split text into a list of TextSegments
    """
    parts: list[TextSegment] = []
    # Match <table...>...</table> blocks
    # Also handle unclosed <table> blocks (truncated API data) — match to end
    table_re = re.compile(
        r"(<table[\s>].*?</table>|<table[\s>].*$)",
        re.IGNORECASE | re.DOTALL,
    )
    last_end = 0
    for m in table_re.finditer(text):
        if m.start() > last_end:
            parts.append(TextSegment("text", text[last_end : m.start()]))
        table_html = m.group(1)
        # If unclosed, add a closing tag
        if not re.search(r"</table>\s*$", table_html, re.IGNORECASE):
            table_html += "</table>"
        parts.append(TextSegment("html_table", table_html))
        last_end = m.end()
    if last_end < len(text):
        parts.append(TextSegment("text", text[last_end:]))
    return parts
