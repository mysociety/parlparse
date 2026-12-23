"""
Resolve revisions against the published AIMS answer and retain safe formatting.
"""

from __future__ import annotations

import logging
import re
from collections.abc import MutableMapping
from urllib.parse import urljoin, urlsplit
from xml.sax.saxutils import escape

import httpx
from bs4 import BeautifulSoup, Comment, Tag
from mysoc_validator.models.consts import Chamber, IdentifierScheme
from mysoc_validator.models.transcripts import SpeechItem
from mysoc_validator.models.xml_base import MixedContentHolder
from pydantic import BaseModel

from pyscraper.regmem.funcs import get_popolo
from pyscraper.scraper_http import GetClient

from .download import WrittenAnswer

logger = logging.getLogger(__name__)
FORMAT_HINT = re.compile(
    r"[\t\v]|https?://|\b(?:tables?|attached|attachments?|hyperlinks?)\b", re.I
)
ANSWER_BODY = re.compile(
    r"(?:Revised )?Answer:\s*<br\s*/?>\s*<html\b[^>]*>\s*<head\b.*?<body\b[^>]*>(.*?)</body>",
    re.I | re.S,
)


class PublishedAnswer(BaseModel):
    """
    Invalidate a cached selection when the API's candidate answers change.
    """

    reference: str
    candidates: list[str]
    html: str


def tabler_id(row: WrittenAnswer) -> str:
    people = get_popolo().persons
    if row.tabler_person_id:
        try:
            return people.from_identifier(
                str(row.tabler_person_id), scheme=IdentifierScheme.NI_ASSEMBLY
            ).id
        except ValueError:
            pass
    name = re.sub(
        r"^(?:Mr|Mrs|Ms|Miss|Dr|Sir)\.?\s+|\s+(?:KC|QC|MLA)$",
        "",
        row.tabler_name.strip(),
    )
    try:
        person = people.from_name(
            name, chamber_id=Chamber.NORTHERN_IRELAND, date=row.tabled_date.date()
        )
    except ValueError:
        person = None
    if person:
        return person.id
    logger.warning("Unresolved tabler %s for %s", row.tabler_name, row.reference)
    return "unknown"


def xml_text(text: str) -> str:
    """
    Word line breaks include vertical tabs, which XML 1.0 forbids.
    """
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text)


def plain_content(text: str) -> MixedContentHolder:
    text = xml_text(text)
    return MixedContentHolder(text=text, raw=escape(text))


def parse_print_page(
    page: str, reference: str, candidates: list[str]
) -> PublishedAnswer:
    """
    The print form embeds a second HTML document after the answer label.
    Extract it before parsing because HTML parsers merge the two bodies.
    """
    heading = BeautifulSoup(page, "lxml").find("h1")
    body = ANSWER_BODY.search(page)
    if not heading or heading.get_text(strip=True) != reference or not body:
        raise ValueError(f"Unexpected AIMS print page for {reference}")
    html = body[1]
    text = BeautifulSoup(html, "lxml").get_text()
    if not any(
        "".join(text.split()) == "".join(candidate.split()) for candidate in candidates
    ):
        raise ValueError(f"Published text does not match {reference}")
    return PublishedAnswer(reference=reference, candidates=candidates, html=html)


def formatted_items(html: str, url: str) -> list[SpeechItem]:
    """
    Preserve AIMS paragraphs and table cells without carrying Word styles into XML.
    """
    soup = BeautifulSoup(xml_text(html), "lxml")
    body = soup.body
    if not body:
        raise ValueError(f"Empty answer at {url}")
    for comment in body.find_all(string=lambda node: isinstance(node, Comment)):
        comment.extract()
    for tag in body.select("script, style"):
        tag.decompose()
    for tag in body.find_all(True):
        attrs = tag.attrs
        tag.attrs = {}
        if tag.name == "a" and attrs.get("href"):
            href = urljoin(url, str(attrs["href"]))
            if urlsplit(href).scheme in {"https", "http", "mailto"}:
                tag["href"] = href
        elif tag.name in {"td", "th"}:
            for key in ("rowspan", "colspan"):
                if str(attrs.get(key, "")).isdigit():
                    tag[key] = attrs[key]
        elif tag.name == "div":
            if tag.find(["table", "div", "ul", "ol", "p"]):
                tag.unwrap()
            else:
                tag.name = "p"
        elif tag.name not in {
            "p",
            "strong",
            "em",
            "b",
            "i",
            "br",
            "sup",
            "sub",
            "ul",
            "ol",
            "li",
            "table",
            "tr",
            "tbody",
            "thead",
            "tfoot",
            "caption",
        }:
            tag.unwrap()

    items: list[SpeechItem] = []
    inline = soup.new_tag("p")

    def emit(block: Tag) -> None:
        text = block.get_text().strip()
        if text:
            content = MixedContentHolder(text=text, raw=block.decode_contents().strip())
            items.append(SpeechItem(tag=block.name, content=content))

    for node in list(body.children):
        if isinstance(node, Tag) and node.name in {"p", "ul", "ol", "table"}:
            emit(inline)
            inline.clear()
            emit(node)
        else:
            inline.append(node)
    emit(inline)
    if not items:
        raise ValueError(f"No usable text at {url}")
    return items


def resolve_answer(
    rows: list[WrittenAnswer],
    details: MutableMapping[str, PublishedAnswer],
    client: GetClient | None,
) -> list[SpeechItem]:
    """
    Identical joint replies share an office. Never choose a revision by row order.
    """
    row = rows[0]
    if any(
        other.model_copy(update={"answer_plain_text": row.answer_plain_text}) != row
        for other in rows[1:]
    ):
        raise ValueError(f"Inconsistent question metadata for {row.reference}")
    candidates = sorted({item.answer_plain_text for item in rows})
    key = str(row.document_id)
    conflict = len(candidates) > 1
    if conflict or FORMAT_HINT.search(row.answer_plain_text):
        detail = details.get(key)
        if detail and (
            detail.reference != row.reference or detail.candidates != candidates
        ):
            detail = None
        try:
            if not detail and client:
                response = client.get(row.url)
                response.raise_for_status()
                detail = parse_print_page(response.text, row.reference, candidates)
            if detail:
                items = formatted_items(detail.html, row.url)
                if key not in details or details[key] != detail:
                    details[key] = detail
                return items
        except (ValueError, httpx.HTTPError) as error:
            if conflict:
                raise ValueError(
                    f"Cannot verify revision for {row.reference}: {error}"
                ) from error
            logger.warning("Using plain text for %s: %s", row.reference, error)
        if conflict:
            raise ValueError(f"Missing published revision for {row.reference}")
    return [SpeechItem(tag="p", content=plain_content(row.answer_plain_text))]
