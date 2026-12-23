"""
Convert Scottish Parliament written questions/answers to
TheyWorkForYou XML format.

Uses mysoc_validator transcript models to build the XML output.
"""

from __future__ import annotations

import datetime
import re
from itertools import groupby
from pathlib import Path

from mysoc_validator.models.consts import Chamber, IdentifierScheme
from mysoc_validator.models.popolo import Person
from mysoc_validator.models.transcripts import (
    MajorHeading,
    MinorHeading,
    Question,
    Reply,
    SpeechItem,
    Transcript,
)

from pyscraper.regmem.funcs import get_popolo

from .api_models import SPQuestion
from .cleanup import plain_content
from .text_processing import text_to_speech_items

SP_QUESTION_URL = (
    "https://www.parliament.scot/chamber-and-committees/"
    "questions-and-answers/question?ref={event_id}"
)

GID_PREFIX = "uk.org.publicwhip/spwa"
UNKNOWN_ANSWERER = "uk.org.publicwhip/person/0"


def get_asker(msp_id: int) -> Person | None:
    """
    Resolve a Scottish Parliament identifier to a Popolo person.
    """
    try:
        return get_popolo().persons.from_identifier(
            str(msp_id), scheme=IdentifierScheme.SCOTPARL
        )
    except ValueError:
        return None


def person_id_from_name(name: str, date: datetime.date, verbose: bool = False) -> str:
    """
    Prefer names valid on the answer date. Never guess an ambiguous match.
    """
    clean_name = re.sub(
        r"\s*\(on behalf of.*\)$", "", " ".join(name.split()), flags=re.IGNORECASE
    )
    persons = get_popolo().persons
    for historical in (False, True):
        try:
            person = persons.from_name(
                clean_name,
                chamber_id=Chamber.SCOTLAND,
                date=date,
                include_historical_names=historical,
            )
        except ValueError:
            break
        if person:
            return person.id
    if verbose:
        print(f"Warning: Could not resolve answerer name '{name}' to a person ID")
    return UNKNOWN_ANSWERER


def build_question(
    question: SPQuestion,
    asker: Person | None,
    answer_date: datetime.date,
    base_id: str,
    url: str,
) -> Question:
    """
    Build the question, including any declaration of interest.
    """
    name = asker.get_main_name(answer_date) if asker else None
    items = text_to_speech_items(question.item_text, qnum=question.event_id)
    if question.registered_interest:
        items.insert(
            0,
            SpeechItem.model_validate(
                {
                    "tag": "p",
                    "class": "interest-declaration",
                    "content": plain_content("An interest was declared."),
                }
            ),
        )
    return Question(
        id=f"{base_id}.q0",
        speakername=name.nice_name() if name else f"MSPID {question.msp_id}",
        person_id=asker.id if asker else "unknown",
        spid=question.event_id,
        url=url,
        items=items,
    )


def build_reply(
    question: SPQuestion,
    answer_date: datetime.date,
    base_id: str,
    url: str,
    verbose: bool,
) -> Reply:
    """
    Attribute a reply to the answering MSP or the Scottish Government.
    """
    name = question.answered_by_msp or "Scottish Government"
    person_id = (
        UNKNOWN_ANSWERER
        if name == "Scottish Government"
        else person_id_from_name(name, answer_date, verbose)
    )
    return Reply(
        id=f"{base_id}.r0",
        speakername=name,
        person_id=person_id,
        url=url,
        items=text_to_speech_items(question.answer_text or ""),
    )


def build_transcript_for_date(
    questions: list[SPQuestion],
    answer_date: datetime.date,
    verbose: bool = False,
) -> Transcript:
    """
    Build a transcript for all questions answered on a given date.
    """
    prefix = f"{GID_PREFIX}/{answer_date.isoformat()}"
    headings = [f"Written Answers {answer_date:%A %d %B %Y}", "Scottish Government"]
    items: list[MajorHeading | MinorHeading | Question | Reply] = [
        MajorHeading(
            id=f"{prefix}.{index}.mh",
            nospeaker="true",
            url="",
            content=plain_content(title),
        )
        for index, title in enumerate(headings)
    ]
    missing_ids: set[int] = set()
    for question in sorted(questions, key=lambda q: q.event_id):
        base_id = f"{prefix}.{question.event_id}"
        url = SP_QUESTION_URL.format(event_id=question.event_id)
        items.append(
            MinorHeading(
                id=f"{base_id}.h",
                nospeaker="true",
                url=url,
                content=plain_content(f"Written Question: {question.event_id}"),
            )
        )
        asker = get_asker(question.msp_id)
        if verbose and asker is None and question.msp_id not in missing_ids:
            missing_ids.add(question.msp_id)
            print(f"Warning: Could not find TWFY person ID for MSPID {question.msp_id}")
        items.append(build_question(question, asker, answer_date, base_id, url))
        items.append(build_reply(question, answer_date, base_id, url, verbose))

    return Transcript(items=items)


def convert_questions_to_xml(
    questions: list[SPQuestion],
    output_dir: Path,
    verbose: bool = False,
) -> list[Path]:
    """
    Convert a list of answered written questions into per-day XML files.

    Groups questions by answer date and writes one XML file per day.
    Returns list of paths written.
    """
    output_dir.mkdir(parents=True, exist_ok=True)

    sorted_questions = sorted(
        questions, key=lambda q: q.answer_date_only or datetime.date.min
    )
    written_paths = []

    for answer_date, group in groupby(
        sorted_questions, key=lambda q: q.answer_date_only
    ):
        if answer_date is None:
            continue

        day_questions = list(group)
        transcript = build_transcript_for_date(
            day_questions, answer_date, verbose=verbose
        )

        filename = f"spwa{answer_date.isoformat()}.xml"
        dest_path = output_dir / filename
        transcript.to_xml_path(dest_path)
        written_paths.append(dest_path)

        if verbose:
            print(
                f"Wrote {len(day_questions)} questions for {answer_date} to {dest_path}"
            )

    return written_paths
