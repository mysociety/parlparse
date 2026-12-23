from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from mysoc_validator.models.transcripts import Question, Reply, Transcript

from pyscraper.ni_wrans import convert
from pyscraper.ni_wrans.convert import write_transcripts
from pyscraper.ni_wrans.download import AnswerDay, WrittenAnswer

DAY = date(2024, 6, 4)


@pytest.fixture(autouse=True)
def mock_tabler(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(convert, "tabler_id", lambda row: "unknown")


def test_joint_reply_and_special_characters(
    tmp_path: Path, answer: WrittenAnswer
) -> None:
    row = answer.model_copy(
        update={
            "reference": "AQO 617/22-27",
            "minister_title": "First Minister and deputy First Minister",
            "answer_plain_text": "A & B\x0b<5",
        }
    )
    day = AnswerDay(DAY, [row, row])
    assert write_transcripts([day], tmp_path, {}) == 1
    path = tmp_path / "niwa2024-06-04.xml"
    transcript = Transcript.from_xml_path(path)
    questions = [item for item in transcript.items if isinstance(item, Question)]
    replies = [item for item in transcript.items if isinstance(item, Reply)]
    assert len(questions) == len(replies) == 1
    assert questions[0].items[0].qnum == row.reference
    assert questions[0].id == "uk.org.publicwhip/ni-wrans/2024-06-04.395108.q0"
    assert replies[0].person_id == "unknown"
    assert replies[0].speakername == row.minister_title
    assert str(replies[0]) == "A & B <5"
    assert write_transcripts([day], tmp_path, {}) == 0


def test_unresolved_revision_preserves_day(
    tmp_path: Path, answer: WrittenAnswer
) -> None:
    write_transcripts([AnswerDay(DAY, [answer])], tmp_path, {})
    path = tmp_path / "niwa2024-06-04.xml"
    before = path.read_bytes()
    changed = answer.model_copy(update={"answer_plain_text": "Revised answer"})
    with pytest.raises(ValueError, match="395108"):
        write_transcripts([AnswerDay(DAY, [answer, changed])], tmp_path, {})
    assert path.read_bytes() == before
    with pytest.raises(ValueError, match="empty response"):
        write_transcripts([AnswerDay(DAY, [])], tmp_path, {})
    assert path.read_bytes() == before
    assert write_transcripts([AnswerDay(DAY, [changed])], tmp_path, {}) == 1
    assert b"Revised answer" in path.read_bytes()
    assert b"395108.r0" in path.read_bytes()


def test_cli_offline_rebuild(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: WrittenAnswer
) -> None:
    import json

    from typer.testing import CliRunner

    from pyscraper.ni_wrans import __main__ as cli

    monkeypatch.setattr(cli, "cache_dir", tmp_path)
    monkeypatch.setattr(cli, "output_dir", tmp_path / "out")
    row = answer.model_dump(mode="json", by_alias=True)
    (tmp_path / "2024-06-04_2024-06-04.json").write_text(
        json.dumps({"QuestionsList": {"Question": row}})
    )
    runner = CliRunner()
    for count in (1, 0):
        result = runner.invoke(cli.app, ["rebuild"])
        assert result.exit_code == 0, result.output
        assert f"{count} XML files updated" in result.output
