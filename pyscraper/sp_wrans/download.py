"""
Download written questions data from the Scottish Parliament API
and cache it locally.
"""

from __future__ import annotations

from pathlib import Path

import requests
from pydantic import TypeAdapter

from .api_models import SPQuestion

API_URL = "https://data.parliament.scot/api/motionsquestionsanswersquestions"


question_list = TypeAdapter(list[SPQuestion])


def download_questions(
    year: int,
    cache_dir: Path,
    force_refresh: bool = False,
) -> list[SPQuestion]:
    """
    Download questions for a given year from the Scottish Parliament API.
    Caches the raw JSON response locally.
    """
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"questions_{year}.json"

    if cache_file.exists() and not force_refresh:
        return question_list.validate_json(cache_file.read_bytes())

    response = requests.get(API_URL, params={"year": year}, timeout=60)
    response.raise_for_status()
    questions = question_list.validate_json(response.content)
    cache_file.write_bytes(response.content)
    return questions


def get_written_answered_questions(
    year: int,
    cache_dir: Path,
    force_refresh: bool = False,
) -> list[SPQuestion]:
    """
    Download and filter to only written questions that have been answered.
    """
    all_questions = download_questions(year, cache_dir, force_refresh=force_refresh)
    return [q for q in all_questions if q.is_written and q.is_answered]
