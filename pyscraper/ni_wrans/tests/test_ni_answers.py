from __future__ import annotations

from unittest.mock import Mock

import httpx
import pytest
from mysoc_validator.models.consts import Chamber

from pyscraper.ni_wrans import answers
from pyscraper.ni_wrans.answers import (
    PublishedAnswer,
    parse_print_page,
    resolve_answer,
    tabler_id,
)
from pyscraper.ni_wrans.download import WrittenAnswer


def print_page(reference: str, html: str) -> str:
    return f"<div><h1>{reference}</h1><br>Revised Answer:<br><html><head/><body>{html}</body></html></div>"


@pytest.mark.parametrize(
    "number,ref,first,second,selected",
    [
        (389807, 7183, "You previously asked", "Following my response", 0),
        (395108, 9337, "(i) The biannual", "This issue is", 0),
        (397815, 10293, "has not yet been agreed", "is extremely challenging", 1),
        (401353, 11839, "29 May 2024", "Details of all ongoing", 0),
        (403503, 12671, "Following discussions", "In my initial reply", 1),
        (403831, 12776, "animals. Industrial action", "animals.", 0),
    ],
)
def test_june_revisions(
    answer: WrittenAnswer, number: int, ref: int, first: str, second: str, selected: int
) -> None:
    """
    Reduced examples of the six June conflicts, including a truncated table.
    """
    reference = f"AQW {ref}/22-27"
    rows = [
        answer.model_copy(
            update={
                "reference": reference,
                "document_id": number,
                "answer_plain_text": text,
            }
        )
        for text in [first, second]
    ]
    published = rows[selected].answer_plain_text
    page = print_page(reference, f"<div>{published}</div>")
    cache: dict[str, PublishedAnswer] = {}
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, text=page))
    ) as client:
        assert resolve_answer(rows, cache, client)[0].content.text == published
    assert resolve_answer(rows[::-1], cache, None)[0].content.text == published
    changed = answer.model_copy(
        update={
            "reference": reference,
            "document_id": number,
            "answer_plain_text": "Amendment",
        }
    )
    with pytest.raises(ValueError, match="Missing published"):
        resolve_answer([rows[0], changed], cache, None)


def test_print_validation_and_formatting(answer: WrittenAnswer) -> None:
    page = print_page(
        answer.reference,
        '<div><table style="width:90%"><tr><td colspan="2"><div><span>Fewer</span> than 5.</div></td></tr></table></div>',
    )
    with pytest.raises(ValueError, match="does not match"):
        parse_print_page(page, answer.reference, ["Wrong"])
    with pytest.raises(ValueError, match="Unexpected"):
        parse_print_page(page, "Other", [answer.answer_plain_text])
    old = answer.model_copy(update={"answer_plain_text": "Original"})
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, text=page))
    ) as client:
        item = resolve_answer([old, answer], {}, client)[0]
    assert item.tag == "table"
    assert item.content.raw == '<tr><td colspan="2"><p>Fewer than 5.</p></td></tr>'


def test_metadata_conflict(answer: WrittenAnswer) -> None:
    other = answer.model_copy(update={"question_text": "Other"})
    with pytest.raises(ValueError, match="metadata"):
        resolve_answer([answer, other], {}, None)


def test_tabler_fallback(
    monkeypatch: pytest.MonkeyPatch, answer: WrittenAnswer
) -> None:
    popolo = Mock()
    monkeypatch.setattr(answers, "get_popolo", lambda: popolo)
    popolo.persons.from_identifier.side_effect = ValueError("missing")
    popolo.persons.from_name.return_value.id = "uk.org.publicwhip/person/123"
    assert tabler_id(answer) == "uk.org.publicwhip/person/123"
    popolo.persons.from_name.assert_called_once_with(
        "Cathy Mason",
        chamber_id=Chamber.NORTHERN_IRELAND,
        date=answer.tabled_date.date(),
    )
    popolo.persons.from_name.side_effect = ValueError("ambiguous")
    assert tabler_id(answer) == "unknown"
