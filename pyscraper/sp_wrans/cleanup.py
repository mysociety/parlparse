"""
Prepare plain text for inclusion in transcript XML.
"""

from __future__ import annotations

from xml.sax.saxutils import escape

from mysoc_validator.models.xml_base import MixedContentHolder


def plain_content(text: str) -> MixedContentHolder:
    """
    Keep the readable text alongside its XML representation.
    """
    return MixedContentHolder(text=text, raw=escape(text))
