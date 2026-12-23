from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from unittest.mock import Mock
from xml.etree import ElementTree

import httpx
import pytest
from mysoc_validator.models.transcripts import Question, Reply, Transcript
from typer.testing import CliRunner

from pyscraper import scraper_http
from pyscraper.london_mayors_questions import __main__ as cli
from pyscraper.london_mayors_questions import membership, pipeline, scraper, transcript
from pyscraper.london_mayors_questions.models import Answer, QuestionEntry, QuestionPage

DAY = date(2023, 3, 24)
PAGE = """
<table class="styled-table">
<tr><th>Meeting:</th><td>MQT 23 March 2023</td></tr>
<tr><td>Question by:</td><td>Caroline Pidgeon</td></tr>
<tr><td>Reference:</td><td>2023/0123</td></tr>
</table>
<div class="section-title">Question</div>
<h3 class="page-section">Transport &amp; environment</h3>
<div class="rich-text"><p>Caroline Pidgeon: When?</p></div>
<div><h2 id="answer">Answer</h2></div>
<div class="u-space-y-7">
<div class="u-space-y-5"><span>Date: Thursday 23 March 2023</span>
<p>Officers&nbsp;are <em>drafting</em> a response.</p></div>
<div class="u-space-y-5"><span>Date:</span> Friday 24 March 2023
<div><p><strong><span>Sadiq Khan (Mayor of London):</span></strong> It costs £20 &amp; VAT.</p></div></div>
<div class="u-space-y-5">Date: Friday 24 March 2023<p>Updated.</p></div>
<div class="u-space-y-5">Date: Saturday 25 March 2023<p>&nbsp;</p></div>
</div>
"""


def link(slug: str) -> str:
    return f'<a href="{scraper.SEARCH_PATH}/{slug}">Question</a>'


@pytest.fixture(autouse=True)
def offline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "CACHE_PATH", tmp_path / "questions.sqlite")
    monkeypatch.setattr(transcript, "resolve_person_id", lambda name, day: "unknown")


@pytest.fixture
def question() -> QuestionPage:
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, text=PAGE))
    ) as client:
        return scraper.fetch_question(client, "transport")


def test_commands(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    searches = []
    downloads = []
    waits = []

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == scraper.SEARCH_PATH:
            params = request.url.params
            searches.append((params["date_from"], params["date_to"]))
            return httpx.Response(200, text=link("transport") * 2)
        downloads.append(request.url.path)
        return httpx.Response(200, text=PAGE)

    client = httpx.Client
    monkeypatch.setattr(
        cli.httpx,
        "Client",
        lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs),
    )
    monkeypatch.setattr(scraper_http.time, "sleep", waits.append)
    runner = CliRunner()
    output = ["--outdir", str(tmp_path)]
    result = runner.invoke(
        cli.app,
        [
            "convert-date-range",
            "--start-date",
            "2023-03-23",
            "--end-date",
            "2023-03-31",
            *output,
        ],
    )
    assert result.exit_code == 0, (result.output, result.exception)
    assert searches == [("23-03-2023", "29-03-2023"), ("30-03-2023", "31-03-2023")]
    assert 5 <= waits[0] <= 5.25 and 1 <= waits[1] <= 1.25
    assert runner.invoke(cli.app, ["update", *output]).exit_code == 0
    assert len(downloads) == 1
    assert (
        "0 unanswered questions out of 1 downloaded"
        in runner.invoke(cli.app, ["unanswered-count"]).output
    )
    path = tmp_path / "lmqs2023-03-24.xml"
    assert list(tmp_path.glob("*.xml")) == [path]
    document = Transcript.from_xml_path(path)
    assert isinstance(document.items[1], Question)
    assert str(document.items[1]) == "When?"
    assert isinstance(document.items[2], Reply)
    assert str(document.items[2]) == "It costs £20 & VAT."
    assert str(document.items[3]) == "Updated."
    mtime = path.stat().st_mtime_ns
    assert (
        runner.invoke(
            cli.app,
            ["rebuild", *output, "--start-date", str(DAY), "--end-date", str(DAY)],
        ).exit_code
        == 0
    )
    assert path.stat().st_mtime_ns == mtime
    assert len(searches) == 3 and len(downloads) == 1
    assert (
        runner.invoke(
            cli.app,
            [
                "convert-date-range",
                "--start-date",
                "2023-03-31",
                "--end-date",
                "2023-03-23",
            ],
        ).exit_code
        == 2
    )


def test_discovery() -> None:
    slug = scraper.DUPLICATE
    keep = [f"{slug}{i}" for i in range(10)] + [f"{slug}-30"]
    pages = iter(["".join(map(link, [slug, slug + "-2", *keep[:-1]])), link(keep[-1])])
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, text=next(pages))
        )
    ) as client:
        assert list(scraper.discover(client, DAY, DAY)) == keep


def test_failed_or_repeated_search() -> None:
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(403))
    ) as client:
        with pytest.raises(httpx.HTTPStatusError):
            list(scraper.discover(client, DAY, DAY))
    html = link("transport") + '<a rel="next">Next</a>'
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, text=html))
    ) as client:
        with pytest.raises(ValueError, match="Repeated"):
            list(scraper.discover(client, DAY, DAY))


def test_dialogue(question: QuestionPage) -> None:
    html = """<p>Our advice: ask <b>The Mayor</b> about it.</p>
    <p><strong>Joe AM:</strong> When? <b>Sarah AM</b>: Now.</p>
    <p>More <em>detail</em>.</p><ul><li><a href="/file">File</a></li></ul>
    <table><tr><td colspan="2">10</td></tr></table><p><strong>Joe AM:</strong></p>"""
    question.answers = [Answer(answered=DAY, html=html, holding=False)] * 2
    xml = transcript.build_transcript(DAY, [question]).model_dump_xml()
    Transcript.model_validate_xml(xml)
    turns = ElementTree.fromstring(xml).findall("reply")
    assert [turn.get("speakername") for turn in turns] == [
        "Mayor of London",
        "Joe AM",
        "Sarah AM",
    ]
    assert turns[1].findtext("p") == "When?"
    assert turns[2].findtext("p") == "Now."
    assert [item.tag for item in turns[2]] == ["p", "p", "ul", "table"]
    assert turns[2].find(".//a").get("href") == "https://www.london.gov.uk/file"
    assert turns[2].find(".//td").get("colspan") == "2"


def test_pending_checks(
    question: QuestionPage, monkeypatch: pytest.MonkeyPatch
) -> None:
    holding = question.model_copy(update={"answers": question.answers[:1]})
    fetch = Mock(side_effect=[holding, holding, question, holding])
    monkeypatch.setattr(pipeline, "fetch_question", fetch)
    cache = {"transport": QuestionEntry(checks=12)}
    for offset in [0, 0, 1, 2, 7, 8, 9]:
        pipeline.update_cache(cache, Mock(), set(), DAY + timedelta(days=offset))
    assert fetch.call_count == 3
    assert cache["transport"].needs_export
    assert pipeline.update_cache(
        cache, Mock(), set(cache), DAY, force_refresh=True
    ) == ["transport"]
    assert cache["transport"].question == question


def test_daily_export(
    question: QuestionPage, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = {"transport": QuestionEntry(question=question, needs_export=True)}
    assert pipeline.export(cache, tmp_path) == 1
    other = question.model_copy(
        update={"reference": "2023/0124", "url": "https://www.london.gov.uk/cycling"}
    )
    cache["cycling"] = QuestionEntry(question=other, needs_export=True)
    with monkeypatch.context() as patch:
        patch.setattr(pipeline, "write_transcript", Mock(side_effect=OSError))
        with pytest.raises(OSError):
            pipeline.export(cache, tmp_path)
    assert cache["cycling"].needs_export
    assert pipeline.export(cache, tmp_path) == 1
    root = ElementTree.parse(tmp_path / "lmqs2023-03-24.xml").getroot()
    assert [item.tag for item in root] == [
        "minor-heading",
        "ques",
        "reply",
        "reply",
    ] * 2
    assert len({item.attrib["id"] for item in root}) == 8
    monkeypatch.setattr(pipeline, "build_transcript", Mock(side_effect=AssertionError))
    assert pipeline.export(cache, tmp_path) == 0


def test_names(caplog: pytest.LogCaptureFixture) -> None:
    assert membership.clean_name("Dr Sian Berry AM (Chair)") == "Siân Berry"
    assert membership.office_label("Transport office") == "Transport office"
    assert "Transport office" in caplog.text


def test_empty_turn_and_attachment() -> None:
    html = PAGE.replace("Updated.", "<strong>The Mayor:</strong>").replace(
        "&nbsp;</p>", '<a href="/report.pdf">Report</a></p>'
    )
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, text=html))
    ) as client:
        page = scraper.fetch_question(client, "attachment")
    assert len(page.answers) == 3
    assert page.answer_dates == {DAY, DAY + timedelta(days=1)}
    xml = transcript.build_transcript(DAY + timedelta(days=1), [page]).model_dump_xml()
    assert 'href="https://www.london.gov.uk/report.pdf"' in xml


def test_stop_on_consecutive_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    cache = {str(i): QuestionEntry() for i in range(5)}
    fetch = Mock(side_effect=ValueError("Missing date"))
    monkeypatch.setattr(pipeline, "fetch_question", fetch)
    with pytest.raises(scraper_http.ScrapePaused):
        pipeline.update_cache(cache, Mock(), set(cache), DAY)
    assert fetch.call_count == 3
    assert all(entry.checks == 0 for entry in cache.values())


def test_historical_and_ambiguous_names(monkeypatch: pytest.MonkeyPatch) -> None:
    people = Mock()
    monkeypatch.setattr(membership, "get_popolo", lambda path: people)
    lookup = people.persons.from_name
    lookup.side_effect = [None, Mock(id="person/1"), ValueError("Ambiguous")]
    assert membership.resolve_person_id("Member AM", DAY) == "person/1"
    assert membership.resolve_person_id("Other AM", DAY) == "unknown"
    assert [
        call.kwargs["include_historical_names"] for call in lookup.call_args_list
    ] == [False, True, False]
