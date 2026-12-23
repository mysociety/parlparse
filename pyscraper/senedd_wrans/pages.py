"""
Read English and Welsh written question pages from the Senedd Record.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup, Tag
from pydantic import BaseModel

Language = Literal["en", "cy"]
SITES = {"en": "https://record.senedd.wales", "cy": "https://cofnod.senedd.cymru"}


def question_url(number: str, language: Language) -> str:
    return f"{SITES[language]}/WrittenQuestion/{number}"


class AnsweredQuestion(BaseModel):
    """
    One published version, retaining the original HTML for offline conversion.
    """

    reference: str
    member_id: str
    name: str
    question_html: str
    office: str
    answered: date
    answer_html: str


class Entry(BaseModel):
    """
    A discovered number can be waiting for either or both versions.
    """

    en: AnsweredQuestion | None = None
    cy: AnsweredQuestion | None = None
    checks: int = 0
    retry_on: date = date.min
    needs_export: bool = False

    @property
    def complete(self) -> bool:
        return self.en is not None and self.cy is not None


def required(root: Tag, selector: str) -> Tag:
    element = root.select_one(selector)
    if element is None:
        raise ValueError(f"Missing Senedd page element {selector}")
    return element


def parse_question(
    html: str, number: str, language: Language
) -> AnsweredQuestion | None:
    """
    Only a dated answer with a body counts. Pending pages also have an answer div.
    """
    document = BeautifulSoup(html, "lxml")
    root = required(document, f"html[lang={language}] .itemContent.writtenQuestion")
    reference = required(root, ".topBar .title").get_text(strip=True)
    if not re.fullmatch(rf"WA?Q{re.escape(number)}", reference):
        raise ValueError(f"Unexpected reference {reference} for {number}")

    answer = root.select_one(".itemContent.answer")
    if answer is None:
        return None
    body = answer.select_one(".itemContent__content")
    if body is None or not body.get_text(strip=True):
        return None

    keyline = " ".join(required(answer, ".keyline").get_text().split())
    match = re.fullmatch(
        r"(?:Answered by|Wedi['’]i ateb gan) (.+?)\s*\|\s*"
        r"(?:Answered on|Wedi['’]i ateb ar) (\d{2}/\d{2}/\d{4})",
        keyline,
    )
    if not match:
        raise ValueError(f"Unrecognised answer heading for {reference}: {keyline}")

    member = required(root, ".memberBar a[href*=UID]")
    uid = parse_qs(urlsplit(str(member["href"])).query).get("UID", [""])[0]
    if not uid.isdigit():
        raise ValueError(f"Missing member ID for {reference}")
    question = required(root, ":scope > .itemContent__content")
    return AnsweredQuestion(
        reference=reference,
        member_id=uid,
        name=required(member, ".name").get_text(strip=True),
        question_html=question.decode_contents(),
        office=match[1].strip(),
        answered=datetime.strptime(match[2], "%d/%m/%Y").date(),
        answer_html=body.decode_contents(),
    )
