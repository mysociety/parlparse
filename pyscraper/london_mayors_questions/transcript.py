"""
Turn cached answer HTML into standard mysoc-validator questions and replies.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from xml.sax.saxutils import escape

from bs4 import BeautifulSoup, Comment, NavigableString, Tag
from mysoc_validator.models.transcripts import (
    MinorHeading,
    Question,
    Reply,
    SpeechItem,
    Transcript,
)
from mysoc_validator.models.xml_base import MixedContentHolder

from .config import get_config
from .membership import office_label, resolve_person_id, speaker_label
from .models import QuestionPage

BLOCKS = {"p", "table", "ul", "ol", "blockquote"}
ALLOWED = BLOCKS | {
    "strong",
    "b",
    "i",
    "em",
    "a",
    "br",
    "sup",
    "sub",
    "li",
    "thead",
    "tbody",
    "tfoot",
    "tr",
    "th",
    "td",
    "caption",
}


def plain_content(text: str) -> MixedContentHolder:
    return MixedContentHolder(text=text, raw=escape(text))


def answer_blocks(html: str, url: str) -> Iterator[Tag]:
    """
    Walk a single DOM. Keep lists and tables intact and split paragraphs at
    recognised bold labels, including consecutive speakers in one paragraph.
    """
    soup = BeautifulSoup(html, "html.parser")
    for comment in soup.find_all(string=lambda node: isinstance(node, Comment)):
        comment.extract()
    for tag in soup.select("script,style"):
        tag.decompose()
    for tag in soup.find_all(True):
        if tag.name == "div" and not tag.find(list(BLOCKS | {"div"})):
            tag.name = "p"
        if tag.name not in ALLOWED:
            tag.unwrap()
            continue
        attrs = tag.attrs
        tag.attrs = {}
        if tag.name == "a" and attrs.get("href"):
            href = urljoin(url, str(attrs["href"]))
            if urlsplit(href).scheme in {"https", "http", "mailto"}:
                tag["href"] = href
        if tag.name in {"td", "th"}:
            for key in ("colspan", "rowspan"):
                if str(attrs.get(key, "")).isdigit():
                    tag[key] = attrs[key]

    soup.smooth()
    paragraph = soup.new_tag("p")
    for block in list(soup.children):
        if isinstance(block, Tag) and block.name in BLOCKS:
            yield paragraph
            paragraph = soup.new_tag("p")
            if block.name != "p":
                yield block
                continue
            nodes = list(block.children)
        else:
            nodes = [block]
        for node in nodes:
            if (
                isinstance(node, Tag)
                and node.name in {"strong", "b"}
                and (
                    node.get_text().rstrip().endswith(":")
                    or str(node.next_sibling).lstrip().startswith(":")
                )
                and speaker_label(node.get_text())
            ):
                yield paragraph
                paragraph = soup.new_tag("p")
                yield node
            else:
                paragraph.append(node)
    yield paragraph


def replies(page: QuestionPage, day: date, root: str) -> list[Reply]:
    """
    Create a reply when a speaker first has content, skipping empty turns.
    """
    result: list[Reply] = []
    bodies = dict.fromkeys(
        answer.html
        for answer in page.answers
        if not answer.holding and answer.answered == day
    )
    for html in bodies:
        speaker = office_label(page.asked_of)
        current: Reply | None = None
        for block in answer_blocks(html, page.url):
            if block.name in {"strong", "b"}:
                speaker = speaker_label(block.get_text()) or speaker
                current = None
                continue
            if (
                block.name == "p"
                and block.contents
                and isinstance(block.contents[0], NavigableString)
            ):
                first = block.contents[0]
                label, colon, rest = str(first).partition(":")
                named = speaker_label(label) if colon else None
                if named:
                    speaker = named
                    current = None
                    first.replace_with(rest.lstrip())
                elif current is None and colon and not label.strip():
                    first.replace_with(rest.lstrip())
            text = block.get_text().strip()
            if not text and not block.select_one("a[href]"):
                continue
            if current is None:
                current = Reply(
                    id=f"{root}.r{len(result)}",
                    speakername=speaker,
                    person_id=resolve_person_id(speaker, day),
                    items=[],
                )
                result.append(current)
            current.items.append(
                SpeechItem(
                    tag=block.name,
                    content=MixedContentHolder(
                        text=text, raw=block.decode_contents().strip()
                    ),
                )
            )
    return result


def build_transcript(day: date, pages: list[QuestionPage]) -> Transcript:
    """
    Use the complete reference, or the slug for a supplementary question.
    """
    prefix = f"{get_config().public_whip_question_id_prefix}{day}"
    items: list[MinorHeading | Question | Reply] = []
    seen: dict[str, QuestionPage] = {}
    for page in sorted(pages, key=lambda q: (q.reference, q.url)):
        reference = (
            page.reference.replace("/", "-") or urlsplit(page.url).path.split("/")[-1]
        )
        root = f"{prefix}.{reference}"
        if root in seen:
            if page.model_copy(update={"url": seen[root].url}) != seen[root]:
                raise ValueError(f"Different London questions share ID {root}")
            continue
        seen[root] = page
        items.append(
            MinorHeading(
                id=f"{root}.h", nospeaker="true", content=plain_content(page.title)
            )
        )
        text = page.text.removeprefix(f"{page.question_by}:").strip()
        items.append(
            Question(
                id=f"{root}.q0",
                url=page.url,
                speakername=page.question_by,
                person_id=resolve_person_id(page.question_by, page.meeting),
                items=[
                    SpeechItem(
                        tag="p",
                        qnum=page.reference or None,
                        content=plain_content(text),
                    )
                ],
            )
        )
        turns = replies(page, day, root)
        if not turns:
            raise ValueError(f"No answer content for {root}")
        items.extend(turns)
    return Transcript(items=items)


def write_transcript(transcript: Transcript, path: Path) -> bool:
    xml = transcript.model_dump_xml()
    Transcript.model_validate_xml(xml)
    if path.exists() and path.read_text() == xml:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".xml.tmp")
    temporary.write_text(xml)
    temporary.replace(path)
    return True
