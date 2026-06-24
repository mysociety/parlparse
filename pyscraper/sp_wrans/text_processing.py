"""
Convert API text and tables into transcript speech items.
"""

from __future__ import annotations

import re
from html import unescape

from mysoc_validator.models.transcripts import SpeechItem
from mysoc_validator.models.xml_base import MixedContentHolder

from .cleanup import plain_content
from .tables import (
    TABLE_HEADER_RE,
    TABLE_TERMINATOR_RE,
    clean_html_table,
    detect_table_columns,
    extract_html_tables,
    lines_to_html_table,
)


def restore_paragraph_breaks(text: str) -> str:
    """
    Restore breaks where the API joins sentences without a space.
    """
    return re.sub(r"([.?!;)\]])(?=[A-Z][a-z])", r"\1\n\n", text)


def paragraph(text: str) -> SpeechItem:
    """
    Normalise whitespace and escape paragraph text for XML.
    """
    return SpeechItem(tag="p", content=plain_content(" ".join(text.split())))


def text_block_to_speech_items(text: str) -> list[SpeechItem]:
    """
    Separate paragraphs and newline-delimited tables in a non-table HTML fragment.
    """
    text = unescape(re.sub(r"<[^>]+>", " ", text)).replace("\xa0", " ")
    lines = [line.strip() for line in restore_paragraph_breaks(text).splitlines()]
    items: list[SpeechItem] = []
    pending: list[str] = []

    def flush_paragraph() -> None:
        if pending:
            items.append(paragraph(" ".join(pending)))
            pending.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if not line:
            flush_paragraph()
        elif TABLE_HEADER_RE.fullmatch(line):
            flush_paragraph()
            items.append(paragraph(line))
            cells: list[str] = []
            while i < len(lines) and not TABLE_TERMINATOR_RE.match(lines[i]):
                if lines[i]:
                    cells.append(lines[i])
                i += 1

            cols = detect_table_columns(cells)
            if cols:
                content = MixedContentHolder(
                    text=" ".join(cells), raw=lines_to_html_table(cells, cols)
                )
                items.append(SpeechItem(tag="table", content=content))
            else:
                items.extend(paragraph(cell) for cell in cells)
        else:
            pending.append(line)

    flush_paragraph()
    return items


def text_to_speech_items(text: str, qnum: str | None = None) -> list[SpeechItem]:
    """
    Parse markup before decoding entities so encoded comparisons stay literal.
    """
    items: list[SpeechItem] = []
    for segment in extract_html_tables(text):
        if segment.kind == "html_table":
            items.append(
                SpeechItem(tag="table", content=clean_html_table(segment.content))
            )
        else:
            items.extend(text_block_to_speech_items(segment.content))

    if not items:
        items.append(paragraph(""))
    if qnum:
        items[0] = items[0].model_copy(update={"qnum": qnum})
    return items
