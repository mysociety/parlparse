from __future__ import annotations

import pytest

from pyscraper.ni_wrans.download import WrittenAnswer


@pytest.fixture
def answer() -> WrittenAnswer:
    return WrittenAnswer.model_validate(
        {
            "DocumentId": "395108",
            "DocumentType": "Question for Written Answer",
            "Reference": "AQW 9337/22-27",
            "TablerName": "Mrs Cathy Mason",
            "TablerPersonId": "99",
            "TabledDate": "2024-03-21T00:00:00+00:00",
            "AnsweredOnDate": "2024-06-04T00:00:00+01:00",
            "QuestionText": "How many households?",
            "MinisterTitle": "Minister for Communities",
            "Department": "Department for Communities",
            "DepartmentID": "85",
            "AnswerPlainText": "Fewer than 5.",
        }
    )
