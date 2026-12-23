from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest
from mysoc_validator.models.transcripts import Question, Reply, Transcript
from pydantic_store import PydanticDBM

from pyscraper import scraper_http
from pyscraper.scraper_http import ScrapePaused, ScraperClient
from pyscraper.senedd_wrans import convert, download
from pyscraper.senedd_wrans.download import question_numbers, update_cache
from pyscraper.senedd_wrans.pages import Entry, parse_question

DAY = date(2024, 11, 14)


def results(
    *numbers: str, total: int | None = None, displayed: int | None = None
) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "Results": [
                f'<div class="writtenQuestion"><a class="detail" href="../WrittenQuestion/{n}">For answer on 14/11/2024</a></div>'
                for n in numbers
            ],
            "MaxDisplay": total if total is not None else len(numbers),
            "CurrentDisplay": displayed if displayed is not None else len(numbers),
            "MoreToShow": True,
        },
    )


def detail(number: str, lang: str, pending: bool = False) -> str:
    heading = (
        "Answered by First Minister | Answered on"
        if lang == "en"
        else "Wedi’i ateb gan Prif Weinidog | Wedi'i ateb ar"
    )
    question = "How much?" if lang == "en" else "Faint?"
    answer = (
        "<p>To be answered by: First Minister</p>"
        if pending
        else f"""
    <span class="keyline">{heading} 19/11/2024</span>
    <div class="itemContent__content">
       <p>£5 &amp; <a href="/details?a=2&amp;b=3">details</a>.</p>
       <table class="layout"><tr><td colspan="2"><b>Less</b> than &lt;5</td></tr></table>
    </div>"""
    )
    return f"""<html lang="{lang}"><div class="itemContent writtenQuestion">
      <div class="topBar"><div class="memberBar">
       <a href="https://business.senedd.wales/mgUserInfo.aspx?UID=143"><span class="name">Member</span></a>
      </div><span class="title">WQ{number}</span></div>
      <div class="itemContent__content"><p>{question}</p></div>
      <div class="itemContent answer">{answer}</div>
    </div></html>"""


def test_capped_search_splits_and_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(download, "SEARCH_LIMIT", 3)

    def respond(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        assert params["Type"] == "7"
        if params["Start"] != params["End"]:
            return results("1", total=3)
        if params["Start"] == DAY.isoformat():
            page = int(params["Page"])
            return results(str(page), total=2, displayed=page)
        assert params["Start"] == "2024-11-15"
        return results("3")

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        assert question_numbers(client, DAY, DAY + timedelta(days=1)) == {"1", "2", "3"}


def test_single_day_cap_uses_members(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(download, "SEARCH_LIMIT", 2)

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/Search/":
            return httpx.Response(
                200, text='<a data-memberid="33"></a><a data-memberid="42"></a>'
            )
        member = request.url.params["MemberID"]
        return results("1", total=2) if member == "-1" else results(member)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        assert question_numbers(client, DAY, DAY) == {"33", "42"}


def test_repeated_page_fails() -> None:
    transport = httpx.MockTransport(lambda request: results("1", total=2))
    with (
        httpx.Client(transport=transport) as client,
        pytest.raises(ValueError, match="Inconsistent"),
    ):
        question_numbers(client, DAY, DAY)


def test_pending_across_runs_and_late_translation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        convert, "person_id", lambda uid: "uk.org.publicwhip/person/123"
    )
    path = tmp_path / "cache.sqlite"
    calls: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/Search/SeeMore":
            return results("94874", "94882") if run == 0 else results()
        number = request.url.path.split("/")[-1]
        lang = "cy" if request.url.host == "cofnod.senedd.cymru" else "en"
        calls.append(lang + number)
        if number == "94882" and lang == "cy" and run == 1:
            return httpx.Response(404)
        return httpx.Response(
            200, text=detail(number, lang, pending=number == "94882" and run == 0)
        )

    for run in range(3):
        day = DAY + timedelta(days=run)
        with (
            httpx.Client(transport=httpx.MockTransport(respond)) as client,
            PydanticDBM[Entry](path) as cache,
        ):
            result = update_cache(client, cache, day, day, today=day)
            assert not result.failures
            assert cache["94882"].complete == (run == 2)
            assert convert.write_transcripts(cache, tmp_path, result.selected) == (
                0 if run == 1 else 2
            )
    assert calls == ["en94874", "cy94874", "en94882", "en94882", "cy94882", "cy94882"]
    for lang in ["en", "cy"]:
        xml = tmp_path / lang / "seneddwa2024-11-19.xml"
        transcript = Transcript.from_xml_path(xml)
        questions = [i for i in transcript.items if isinstance(i, Question)]
        replies = [i for i in transcript.items if isinstance(i, Reply)]
        assert [q.items[0].qnum for q in questions] == ["WQ94874", "WQ94882"]
        assert str(questions[0]) == ("How much?" if lang == "en" else "Faint?")
        assert replies[0].speakername == (
            "First Minister" if lang == "en" else "Prif Weinidog"
        )
        assert replies[0].person_id == "unknown"
        assert replies[0].items[1].tag == "table"
        assert "£5 &" in replies[0].items[0].content.text
        assert 'colspan="2"' in xml.read_text()
        assert "/details?a=2&amp;b=3" in xml.read_text()


def test_older_references_and_wrong_page() -> None:
    html = detail("80000", "en").replace("WQ80000", "WAQ80000")
    question = parse_question(html, "80000", "en")
    assert question and question.member_id == "143" and question.reference == "WAQ80000"
    with pytest.raises(ValueError, match="Unexpected reference"):
        parse_question(html, "80001", "en")
    with pytest.raises(ValueError, match="Missing Senedd"):
        parse_question(html, "80000", "cy")


def test_network_error_does_not_discard_other_questions() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/Search/SeeMore":
            return results("1", "2")
        if request.url.path.endswith("/1"):
            return httpx.Response(503)
        lang = "en" if request.url.host == "record.senedd.wales" else "cy"
        return httpx.Response(200, text=detail("2", lang))

    cache: dict[str, Entry] = {}
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = update_cache(client, cache, DAY, DAY)
    assert result.failures == ["1"]
    assert cache["2"].complete and not cache["1"].complete


def test_refresh_preserves_published_pair_on_mismatch() -> None:
    previous = Entry(
        en=parse_question(detail("1", "en"), "1", "en"),
        cy=parse_question(detail("1", "cy"), "1", "cy"),
    )
    cache = {"1": previous}

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/Search/SeeMore":
            return results("1")
        if request.url.host == "record.senedd.wales":
            return httpx.Response(200, text=detail("1", "en"))
        return httpx.Response(
            200, text=detail("1", "cy").replace("19/11/2024", "20/11/2024")
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = update_cache(client, cache, DAY, DAY, force_refresh=True)
    assert result.failures == ["1"]
    assert cache["1"] == previous


def test_long_pending_question_checked_weekly() -> None:
    cache = {"1": Entry(checks=13)}
    checks = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal checks
        if request.url.path == "/Search/SeeMore":
            return results()
        checks += 1
        return httpx.Response(200, text=detail("1", "en", pending=True))

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        update_cache(client, cache, DAY, DAY)
        assert cache["1"].retry_on == date.today() + timedelta(days=7)
        update_cache(client, cache, DAY, DAY)
        assert checks == 1


def test_pending_checked_once_per_day_even_during_refresh() -> None:
    cache: dict[str, Entry] = {}

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/Search/SeeMore":
            return results("1")
        return httpx.Response(200, text=detail("1", "en", pending=True))

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        update_cache(client, cache, DAY, DAY, today=DAY)
        update_cache(client, cache, DAY, DAY, today=DAY, force_refresh=True)
        assert cache["1"].checks == 1
        update_cache(client, cache, DAY, DAY, today=DAY + timedelta(days=1))
        assert cache["1"].checks == 2


def test_consecutive_failures_stop_after_three_and_reset_on_success() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/Search/SeeMore":
            return results("1", "2", "3", "4", "5", "6", "7")
        if request.url.path.endswith("/3"):
            return httpx.Response(200, text=detail("3", "en", pending=True))
        assert not request.url.path.endswith("/7")
        return httpx.Response(404)

    with (
        httpx.Client(transport=httpx.MockTransport(respond)) as client,
        pytest.raises(ScrapePaused, match="three consecutive"),
    ):
        update_cache(client, {}, DAY, DAY)


def test_stop_preserves_progress(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(scraper_http.time, "sleep", sleeps.append)
    monkeypatch.setattr(scraper_http.random, "uniform", lambda low, high: 0.1)
    day = date(2026, 1, 1)
    path = tmp_path / "cache.db"

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/Search/SeeMore":
            return results()
        if request.url.path.endswith("/1"):
            return httpx.Response(200, text=detail("1", "en", pending=True))
        assert request.url.path.endswith("/2")
        return httpx.Response(429)

    with (
        httpx.Client(transport=httpx.MockTransport(respond)) as client,
        PydanticDBM[Entry](path) as cache,
    ):
        for number in ["1", "2", "3"]:
            cache[number] = Entry()
        with pytest.raises(ScrapePaused, match="3 failed attempts"):
            update_cache(ScraperClient(client), cache, day, day, today=day)
    assert sleeps == [0.6, 0.6, 2.1, 4.1]
    with PydanticDBM[Entry](path) as cache:
        assert cache["1"].retry_on == day + timedelta(days=1)
        assert cache["2"].checks == cache["3"].checks == 0
