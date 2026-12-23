"""
Discover questions by meeting date and parse each page before caching it.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from itertools import count
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, Tag

from pyscraper.scraper_http import GetClient

from .config import get_config
from .membership import speaker_label
from .models import Answer, QuestionPage

SEARCH_PATH = "/who-we-are/what-london-assembly-does/questions-mayor/find-an-answer"
SEARCH_URL = get_config().assembly_domain + SEARCH_PATH
DUPLICATE = "oral-update-mayors-report-supplementary-1"
DATE = re.compile(r"\b(\d{1,2}\s+[A-Za-z]+\s+\d{4})\b")


def discover(client: GetClient, start: date, end: date) -> Iterator[str]:
    """
    Search inclusive weeks. Follow the pager when available, guarding against loops.
    """
    if start > end:
        raise ValueError("Start date is after end date")
    while start <= end:
        last = min(start + timedelta(days=6), end)
        seen: set[str] = set()
        for page in count():
            response = client.get(
                SEARCH_URL,
                params={
                    "date_from": start.strftime("%d-%m-%Y"),
                    "date_to": last.strftime("%d-%m-%Y"),
                    "question_text": "",
                    "sort_by": "date",
                    "sort_order": "ASC",
                    "page": page,
                },
            )
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "lxml")
            slugs: list[str] = []
            for link in soup.select("a[href]"):
                path = urlsplit(str(link["href"])).path.rstrip("/")
                parent, _, slug = path.rpartition("/")
                if parent == SEARCH_PATH and slug:
                    slugs.append(slug)
            new = set(slugs) - seen
            next_link = soup.select_one('a[rel~="next"], .pager__item--next a')
            if (slugs or next_link) and not new:
                raise ValueError(f"Repeated search results for {start} on page {page}")
            seen.update(new)
            for slug in sorted(new):
                # Only the numbered aliases of supplementary 1 are duplicates.
                if (
                    re.fullmatch(rf"{DUPLICATE}(?:-\d+)?", slug)
                    and slug != f"{DUPLICATE}-30"
                ):
                    continue
                yield slug
            if not next_link and len(set(slugs)) < 10:
                break
        start = last + timedelta(days=1)


def required(root: Tag, selector: str) -> Tag:
    element = root.select_one(selector)
    if element is None:
        raise ValueError(f"Missing London question element {selector}")
    return element


def parse_answer_blocks(soup: BeautifulSoup) -> list[Answer]:
    heading = soup.select_one("h2#answer")
    if not heading:
        return []
    container = heading.parent.find_next_sibling("div", class_="u-space-y-7")
    if not container:
        raise ValueError("Missing London answer container")

    answers: list[Answer] = []
    for block in container.select("div.u-space-y-5"):
        # The label and date sometimes span several text nodes.
        nodes = list(block.strings)
        match = re.match(
            r"\s*Date:\s*(?:[A-Za-z]+\s+)?(\d{1,2}\s+[A-Za-z]+\s+\d{4})", "".join(nodes)
        )
        if not match:
            raise ValueError("Missing London answer date")
        remaining = match.end()
        for node in nodes:
            if remaining <= 0:
                break
            node.replace_with(node[remaining:])
            remaining -= len(node)
        text = " ".join(block.get_text(" ", strip=True).split())
        if (
            not text or (text.endswith(":") and speaker_label(text))
        ) and not block.select_one("a[href]"):
            continue
        answers.append(
            Answer(
                answered=datetime.strptime(match[1], "%d %B %Y").date(),
                html=block.decode_contents(),
                holding="officers are drafting a response" in text.casefold()
                or block.select_one(".holding, .no-answer") is not None,
            )
        )
    return answers


def fetch_question(client: GetClient, slug: str) -> QuestionPage:
    url = f"{SEARCH_URL}/{slug}"
    response = client.get(url)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "lxml")
    table = required(soup, "table.styled-table")
    fields: dict[str, str] = {}
    for row in table.select("tr"):
        cells = row.find_all(["th", "td"], recursive=False)
        if len(cells) == 2:
            label = cells[0].get_text(" ", strip=True).rstrip(":").strip().casefold()
            fields[label] = cells[1].get_text(" ", strip=True)
    meeting = DATE.search(fields.get("meeting", ""))
    if not meeting or not fields.get("question by"):
        raise ValueError(f"Missing meeting date or questioner at {url}")
    return QuestionPage(
        url=url,
        title=required(soup, "div.section-title ~ h3.page-section").get_text(
            " ", strip=True
        ),
        text=required(soup, "div.section-title ~ div.rich-text").get_text(
            " ", strip=True
        ),
        question_by=fields["question by"],
        meeting=datetime.strptime(meeting[1], "%d %B %Y").date(),
        reference=fields.get("reference", ""),
        asked_of=fields.get("asked of") or "The Mayor",
        answers=parse_answer_blocks(soup),
    )
