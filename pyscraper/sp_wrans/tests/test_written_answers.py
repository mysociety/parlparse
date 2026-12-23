from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from mysoc_validator.models.consts import Chamber
from mysoc_validator.models.transcripts import Question, Reply, Transcript
from pydantic import ValidationError
from typer.testing import CliRunner

from pyscraper.sp_wrans import __main__ as cli
from pyscraper.sp_wrans import convert
from pyscraper.sp_wrans.download import download_questions
from pyscraper.sp_wrans.text_processing import text_to_speech_items


def test_overlapping_feeds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "cache_dir", tmp_path)
    monkeypatch.setattr(cli, "output_dir", tmp_path)
    monkeypatch.setattr(convert, "get_asker", lambda msp_id: None)
    for year in (2024, 2025):
        question = {
            "UniqueID": year,
            "EventID": f"S6W-{year}",
            "EventTypeID": 1,
            "EventSubTypeID": 1,
            "MSPID": 1,
            "Party": "",
            "Title": "",
            "ItemText": "How much?",
            "RegisteredInterest": True,
            "AnswerDate": "2025-01-06T00:00:00",
            "AnswerText": "Orkney&lt;5 &amp; Shetland &#163;5",
        }
        other = question | {
            "EventID": f"S6W-{year}0",
            "AnswerDate": "2025-01-07T00:00:00",
        }
        (tmp_path / f"questions_{year}.json").write_text(json.dumps([question, other]))

    result = CliRunner().invoke(
        cli.app,
        [
            "convert-date-range",
            "--start-date",
            "2025-01-06",
            "--end-date",
            "2025-01-06",
        ],
    )
    assert result.exit_code == 0, result.output
    path = tmp_path / "spwa2025-01-06.xml"
    assert list(tmp_path.glob("*.xml")) == [path]
    transcript = Transcript.from_xml_path(path)
    questions = [item for item in transcript.items if isinstance(item, Question)]
    assert [q.spid for q in questions] == ["S6W-2024", "S6W-2025"]
    for q in questions:
        assert q.items[0].class_ == "interest-declaration"
        assert q.items[1].qnum == q.spid
    replies = [item for item in transcript.items if isinstance(item, Reply)]
    assert [str(reply) for reply in replies] == ["Orkney<5 & Shetland £5"] * 2


def test_table_preserves_tail_and_question_number() -> None:
    items = text_to_speech_items(
        '<table><tr><td class="x"><b><i>&pound;5</i></b> million &amp; more</td></tr></table>'
        "Next &lt;5 and &gt;2.\n\nFinal paragraph.",
        qnum="S6W-12345",
    )
    assert [item.qnum for item in items] == ["S6W-12345", None, None]
    assert items[0].content.raw == "<tr><td>£5 million &amp; more</td></tr>"
    assert items[0].content.text == "£5 million & more"
    assert items[1].content.text == "Next <5 and >2."
    assert items[1].content.raw == "Next &lt;5 and &gt;2."


def test_flat_table_and_source() -> None:
    items = text_to_speech_items(
        "Table 1:\r\nArea\r\nCost\r\nA &amp; B\r\n&pound;5\r\nSource: data"
    )
    assert [item.tag for item in items] == ["p", "table", "p"]
    assert "<td>A &amp; B</td><td>£5</td>" in items[1].content.raw
    assert items[2].content.text == "Source: data"


def test_historical_name_fallback() -> None:
    day = date(2025, 1, 6)
    with patch.object(convert, "get_popolo") as popolo:
        lookup = popolo.return_value.persons.from_name
        lookup.side_effect = [None, Mock(id="uk.org.publicwhip/person/123")]
        assert (
            convert.person_id_from_name("Old  Name (on behalf of X)", day)
            == "uk.org.publicwhip/person/123"
        )
        assert [
            call.kwargs["include_historical_names"] for call in lookup.call_args_list
        ] == [False, True]
        lookup.assert_called_with(
            "Old Name",
            chamber_id=Chamber.SCOTLAND,
            date=day,
            include_historical_names=True,
        )


def test_ambiguous_name_stays_unresolved() -> None:
    with patch.object(convert, "get_popolo") as popolo:
        lookup = popolo.return_value.persons.from_name
        lookup.side_effect = ValueError("Ambiguous name")
        assert (
            convert.person_id_from_name("Shared Name", date(2025, 1, 6))
            == convert.UNKNOWN_ANSWERER
        )
        lookup.assert_called_once()


def test_bad_refresh_keeps_cache(tmp_path: Path) -> None:
    cache = tmp_path / "questions_2025.json"
    cache.write_bytes(b"[]")
    with patch("pyscraper.sp_wrans.download.requests.get") as get:
        get.return_value.content = b"[{}]"
        with pytest.raises(ValidationError):
            download_questions(2025, tmp_path, force_refresh=True)
    assert cache.read_bytes() == b"[]"
