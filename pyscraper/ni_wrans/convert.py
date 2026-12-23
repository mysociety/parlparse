"""
Convert complete answer days to validated TheyWorkForYou transcripts.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, MutableMapping
from pathlib import Path

from mysoc_validator.models.transcripts import (
    MajorHeading,
    MinorHeading,
    Question,
    Reply,
    SpeechItem,
    Transcript,
)

from pyscraper.scraper_http import GetClient

from .answers import PublishedAnswer, plain_content, resolve_answer, tabler_id
from .download import AnswerDay, WrittenAnswer, write_atomic


def build_transcript(
    day: AnswerDay,
    details: MutableMapping[str, PublishedAnswer],
    client: GetClient | None = None,
) -> Transcript:
    """
    Group by document before sorting by department so joint answers appear once.
    """
    documents: dict[int, list[WrittenAnswer]] = defaultdict(list)
    for row in day.rows:
        documents[row.document_id].append(row)

    prefix = f"uk.org.publicwhip/ni-wrans/{day.day}"
    items: list[MajorHeading | MinorHeading | Question | Reply] = []
    errors: list[str] = []
    department_id = None
    for rows in sorted(
        documents.values(),
        key=lambda group: (group[0].department_id, group[0].document_id),
    ):
        row = rows[0]
        try:
            answer = resolve_answer(rows, details, client)
        except ValueError as error:
            errors.append(f"{row.document_id} ({error})")
            continue
        if row.department_id != department_id:
            department_id = row.department_id
            items.append(
                MajorHeading(
                    id=f"{prefix}.{department_id}.mh",
                    nospeaker="true",
                    content=plain_content(row.department),
                )
            )
        base = f"{prefix}.{row.document_id}"
        items.append(
            MinorHeading(
                id=f"{base}.h",
                nospeaker="true",
                url=row.url,
                content=plain_content(row.reference),
            )
        )
        items.append(
            Question(
                id=f"{base}.q0",
                url=row.url,
                speakername=row.tabler_name,
                person_id=tabler_id(row),
                items=[
                    SpeechItem(
                        tag="p",
                        qnum=row.reference,
                        content=plain_content(row.question_text),
                    )
                ],
            )
        )
        items.append(
            Reply(
                id=f"{base}.r0",
                url=row.url,
                speakername=row.minister_title,
                person_id="unknown",
                items=answer,
            )
        )
    if errors:
        raise ValueError("; ".join(errors))
    return Transcript(items=items)


def write_transcripts(
    days: Iterable[AnswerDay],
    output: Path,
    details: MutableMapping[str, PublishedAnswer],
    client: GetClient | None = None,
) -> int:
    """
    An unresolved document blocks its entire day without blocking other dates.
    """
    failures: list[str] = []
    written = 0
    for day in days:
        path = output / f"niwa{day.day}.xml"
        if not day.rows:
            if path.exists():
                failures.append(
                    f"{day.day}: empty response for a previously published day"
                )
            continue
        try:
            transcript = build_transcript(day, details, client)
            xml = transcript.model_dump_xml()
            Transcript.model_validate_xml(xml)
        except (ValueError, SyntaxError) as error:
            failures.append(f"{day.day}: {error}")
            continue
        data = xml.encode("utf-8")
        if not path.exists() or path.read_bytes() != data:
            write_atomic(path, data)
            written += 1
    if failures:
        raise ValueError("Days left unchanged:\n" + "\n".join(failures))
    return written
