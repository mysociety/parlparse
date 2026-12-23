"""
Write parallel English and Welsh transcripts grouped by actual answer date.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Comment, NavigableString, Tag
from mysoc_validator.models.consts import IdentifierScheme
from mysoc_validator.models.transcripts import (
    MajorHeading,
    MinorHeading,
    Question,
    Reply,
    SpeechItem,
    Transcript,
)
from mysoc_validator.models.xml_base import MixedContentHolder

from pyscraper.regmem.funcs import get_popolo

from .pages import Entry, Language, question_url

LANGUAGES: tuple[Language, ...] = ("en", "cy")
BLOCKS = {"p", "table", "ul", "ol", "blockquote"}
ALLOWED = BLOCKS | {
    "a",
    "strong",
    "b",
    "em",
    "i",
    "br",
    "sup",
    "sub",
    "li",
    "thead",
    "tbody",
    "tfoot",
    "tr",
    "td",
    "th",
    "caption",
}


def speech_items(html: str, url: str) -> list[SpeechItem]:
    """
    Keep links, lists and tables while stripping layout and non-content markup.
    """
    soup = BeautifulSoup(html, "lxml")
    body = soup.body
    if body is None:
        raise ValueError(f"No text in {url}")
    for comment in body.find_all(string=lambda node: isinstance(node, Comment)):
        comment.extract()
    for tag in body.select("style, script"):
        tag.decompose()
    for tag in body.find_all(True):
        if tag.name == "div":
            tag.insert_after(soup.new_tag("br"))
        if tag.name not in ALLOWED:
            tag.unwrap()
            continue
        attrs = tag.attrs
        tag.attrs = {}
        if tag.name == "a" and attrs.get("href"):
            target = urljoin(url, str(attrs["href"]))
            if urlsplit(target).scheme in ("http", "https", "mailto"):
                tag["href"] = target
        if tag.name in {"td", "th"}:
            for key in ("colspan", "rowspan"):
                if key in attrs and str(attrs[key]).isdigit():
                    tag[key] = attrs[key]

    items: list[SpeechItem] = []
    inline = soup.new_tag("p")

    def emit(block: Tag) -> None:
        text = block.get_text().strip()
        if text:
            content = MixedContentHolder(
                text=text, raw=block.decode_contents(formatter="minimal").strip()
            )
            items.append(SpeechItem(tag=block.name, content=content))

    for node in list(body.children):
        if isinstance(node, Tag) and node.name in BLOCKS:
            emit(inline)
            inline.clear()
            emit(node)
        elif isinstance(node, (Tag, NavigableString)):
            inline.append(node)
    emit(inline)
    if not items:
        raise ValueError(f"Empty written question or answer in {url}")
    return items


def person_id(member_id: str) -> str:
    try:
        return (
            get_popolo()
            .persons.from_identifier(member_id, scheme=IdentifierScheme.SENEDD)
            .id
        )
    except ValueError:
        return "unknown"


def build_transcript(
    day: date, numbers: list[str], cache: Mapping[str, Entry], language: Language
) -> Transcript:
    prefix = f"uk.org.publicwhip/senedd-wrans/{language}/{day}"
    title = "Written Answers" if language == "en" else "Atebion Ysgrifenedig"
    items: list[MajorHeading | MinorHeading | Question | Reply] = [
        MajorHeading(
            id=f"{prefix}.0.mh",
            nospeaker="true",
            content=MixedContentHolder(text=title, raw=title),
        )
    ]
    for number in sorted(numbers, key=int):
        entry = cache[number]
        version = entry.en if language == "en" else entry.cy
        if version is None:
            raise ValueError(f"Missing {language} version of {number}")
        url = question_url(number, language)
        ref = version.reference
        base = f"{prefix}.{ref}"
        items.append(
            MinorHeading(
                id=f"{base}.h",
                nospeaker="true",
                url=url,
                content=MixedContentHolder(text=ref, raw=ref),
            )
        )
        question = speech_items(version.question_html, url)
        question[0].qnum = ref
        items.append(
            Question(
                id=f"{base}.q0",
                speakername=version.name,
                person_id=person_id(version.member_id),
                url=url,
                items=question,
            )
        )
        items.append(
            Reply(
                id=f"{base}.r0",
                speakername=version.office,
                person_id="unknown",
                url=url,
                items=speech_items(version.answer_html, url),
            )
        )
    return Transcript(items=items)


def write_transcripts(
    cache: Mapping[str, Entry], output: Path, selected: set[str] | None = None
) -> int:
    """
    Include all cached questions for each affected day, even from other searches.
    """
    days: dict[date, list[str]] = defaultdict(list)
    for number, entry in cache.items():
        if entry.en and entry.cy:
            days[entry.en.answered].append(number)
    written = 0
    for day, numbers in sorted(days.items()):
        if selected is not None and selected.isdisjoint(numbers):
            continue
        versions = {
            lang: build_transcript(day, numbers, cache, lang).model_dump_xml()
            for lang in LANGUAGES
        }
        for lang, xml in versions.items():
            path = output / lang / f"seneddwa{day}.xml"
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists() or path.read_text() != xml:
                temporary = path.with_suffix(".xml.tmp")
                temporary.write_text(xml)
                temporary.replace(path)
                written += 1
    return written
