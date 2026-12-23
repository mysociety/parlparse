"""
Download and reconcile complete date ranges from the Assembly questions service.
"""

from __future__ import annotations

import calendar
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal, NamedTuple, Self

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator
from pydantic.alias_generators import to_pascal

from pyscraper.scraper_http import GetClient

API = "https://data.niassembly.gov.uk/questions_json.ashx"
METHOD = "GetQuestionsForWrittenAnswer_AnsweredInRange"
DAY = timedelta(days=1)


class WrittenAnswer(BaseModel):
    """
    Preserve local midnight on the Assembly's timestamps, including summer time.
    """

    model_config = ConfigDict(alias_generator=to_pascal, str_min_length=1)

    document_id: PositiveInt
    document_type: Literal["Question for Written Answer"]
    reference: str
    tabler_name: str
    tabler_person_id: PositiveInt | None = None
    tabled_date: datetime
    answered_on_date: datetime
    question_text: str
    minister_title: str
    department: str
    department_id: PositiveInt = Field(alias="DepartmentID")
    answer_plain_text: str

    @model_validator(mode="after")
    def check_content(self) -> Self:
        if not self.answer_plain_text.strip() or not self.question_text.strip():
            raise ValueError(f"Missing question or answer for {self.document_id}")
        if self.tabled_date.date() > self.answered_on_date.date():
            raise ValueError(f"Question {self.document_id} answered before tabling")
        return self

    @property
    def url(self) -> str:
        return f"https://aims.niassembly.gov.uk/questions/printquestionsummary.aspx?docid={self.document_id}"


class QuestionList(BaseModel):
    question: list[WrittenAnswer] | WrittenAnswer = Field(alias="Question")


class Response(BaseModel):
    model_config = ConfigDict(extra="forbid")
    questions: QuestionList | None = Field(alias="QuestionsList")


class DateRange(NamedTuple):
    start: date
    end: date

    def months(self) -> Iterator[DateRange]:
        """
        Split an inclusive range at month boundaries.
        """
        if self.start > self.end:
            raise ValueError("Start date is after end date")
        start = self.start
        while start <= self.end:
            last = calendar.monthrange(start.year, start.month)[1]
            end = min(start.replace(day=last), self.end)
            yield DateRange(start, end)
            start = end + DAY

    def parse(self, data: bytes) -> list[WrittenAnswer]:
        result = Response.model_validate_json(data)
        if result.questions is None:
            return []
        rows = result.questions.question
        if isinstance(rows, WrittenAnswer):
            rows = [rows]
        for row in rows:
            if not self.start <= row.answered_on_date.date() <= self.end:
                raise ValueError(
                    f"Answer {row.document_id} outside requested range {self}"
                )
        return rows


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)


def download(
    client: GetClient, directory: Path, period: DateRange, refresh: bool = False
) -> None:
    """
    Keep raw API rows, including duplicates, and replace only after validation.
    """
    for window in period.months():
        path = directory / f"{window.start}_{window.end}.json"
        if path.exists() and not refresh:
            continue
        response = client.get(
            API,
            params={
                "m": METHOD,
                "startdate": window.start.strftime("%Y/%m/%d"),
                "enddate": window.end.strftime("%Y/%m/%d"),
            },
        )
        response.raise_for_status()
        window.parse(response.content)
        write_atomic(path, response.content)


class AnswerDay(NamedTuple):
    day: date
    rows: list[WrittenAnswer]


def cached_days(
    directory: Path, period: DateRange | None = None
) -> Iterator[AnswerDay]:
    """
    Use the latest complete snapshot per day, including explicit empty days.
    Read each relevant file once and keep at most one response in memory.
    """
    seen: set[date] = set()
    for path in sorted(
        directory.glob("????-??-??_????-??-??.json"),
        key=lambda p: p.stat().st_mtime_ns,
        reverse=True,
    ):
        window = DateRange(*map(date.fromisoformat, path.stem.split("_")))
        start = max(period.start, window.start) if period else window.start
        end = min(period.end, window.end) if period else window.end
        days: dict[date, list[WrittenAnswer]] = {}
        while start <= end:
            if start not in seen:
                days[start] = []
            start += DAY
        if not days:
            continue
        for row in window.parse(path.read_bytes()):
            day = row.answered_on_date.date()
            if day in days:
                days[day].append(row)
        seen.update(days)
        for day, rows in days.items():
            yield AnswerDay(day, rows)
