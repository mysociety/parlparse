from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import Mock

import httpx
import pytest

from pyscraper.london_mayors_questions import membership, scraper
from pyscraper.london_mayors_questions.models import QuestionPage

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


@pytest.fixture
def question() -> QuestionPage:
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, text=PAGE))
    ) as client:
        return scraper.fetch_question(client, "transport")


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
