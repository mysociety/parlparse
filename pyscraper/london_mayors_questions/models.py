"""
Store the original answer HTML so formatting can be revised offline.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field


class Answer(BaseModel):
    answered: date
    html: str
    holding: bool


class QuestionPage(BaseModel):
    url: str
    title: str
    text: str
    meeting: date
    question_by: str
    reference: str = ""
    asked_of: str = "The Mayor"
    answers: list[Answer] = Field(default_factory=list)

    @property
    def answer_dates(self) -> set[date]:
        return {answer.answered for answer in self.answers if not answer.holding}


class QuestionEntry(BaseModel):
    """
    A discovered slug starts without a page. Only substantive answers trigger export.
    """

    question: QuestionPage | None = None
    checks: int = 0
    retry_on: date = date.min
    needs_export: bool = False

    @property
    def answer_dates(self) -> set[date]:
        return self.question.answer_dates if self.question else set()
