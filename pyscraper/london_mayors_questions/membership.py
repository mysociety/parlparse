"""
Resolve London Assembly members and office holders on the relevant date.
"""

from __future__ import annotations

import logging
import re
from datetime import date

from mysoc_validator.models.consts import Chamber

from pyscraper.regmem.funcs import get_popolo
from pyscraper.settings import settings

from .config import get_config

logger = logging.getLogger(__name__)


def office_label(label: str) -> str:
    """
    Prefer specific office names and retain unfamiliar labels for the transcript.
    """
    offices = get_config().office_map
    for alias, title in offices.items():
        if label.casefold() in (alias.casefold(), title.casefold()):
            return title
    for alias, title in offices.items():
        if re.search(rf"\b(?:{re.escape(alias)}|{re.escape(title)})\b", label, re.I):
            return title
    logger.warning("Unrecognised London office: %s", label)
    return label


def speaker_label(text: str) -> str | None:
    """
    Recognise a complete speaker label, leaving ordinary colons in the answer.
    """
    label = " ".join(text.split()).rstrip(":").strip()
    offices = get_config().office_map
    if label in offices:
        return offices[label]
    if label in offices.values() or re.fullmatch(
        r"[^:]{1,65} AM(?: \([^()]+\))?", label
    ):
        return label
    if (
        "(" in label
        and label.endswith(")")
        and label.rsplit("(", 1)[1][:-1] in offices.values()
    ):
        return label
    return None


def clean_name(name: str) -> str:
    config = get_config()
    offices = set(config.office_map) | set(config.office_map.values())
    name = " ".join(name.split())
    while True:
        previous = name
        for pattern in config.name_regex_to_strip:
            name = re.sub(pattern, "", name)
        for title in offices:
            name = name.removesuffix(f" ({title})")
        if name == previous:
            return config.name_corrections.get(name, name)


def person_id_for_office(office: str, day: date) -> str | None:
    people = get_popolo(settings.memberdata_path / "people.json")
    holders = {
        member.person_id
        for post in people.posts.get_matching_values("label", office)
        for member in people.memberships.get_matching_values("post_id", post.id)
        if member.start_date <= day <= member.end_date
    }
    return next(iter(holders)) if len(holders) == 1 else None


def resolve_person_id(name: str, day: date) -> str:
    """
    Keep ambiguous matches unattributed. Only retry a miss with historical names.
    """
    if name in get_config().office_map.values():
        return person_id_for_office(name, day) or "unknown"

    persons = get_popolo(settings.memberdata_path / "people.json").persons
    cleaned = clean_name(name)
    for historical in (False, True):
        try:
            person = persons.from_name(
                cleaned,
                chamber_id=Chamber.LONDON,
                date=day,
                include_historical_names=historical,
            )
        except ValueError:
            break
        if person:
            return person.id
    logger.warning("Unknown or ambiguous London speaker %s on %s", name, day)
    return "unknown"
