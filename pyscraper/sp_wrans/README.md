# Scottish Parliament Written Questions Scraper

Converts Scottish Parliament written questions and answers from the [Scottish Parliament API](https://data.parliament.scot/) into TheyWorkForYou XML format.

## Overview

All commands select questions by answer date. The API groups questions by submission year, so the scraper also reads the preceding year's feed where available (from 2011 onwards). It combines the results before writing each day's XML.

## Usage

The module provides a CLI via `poetry run python -m pyscraper.sp_wrans`:

### Convert a single answer year (defaults to the current year)
```bash
poetry run python -m pyscraper.sp_wrans convert --year 2024
```

### Convert all years (2011-present)
```bash
poetry run python -m pyscraper.sp_wrans convert-all
```

### Convert a specific date range
```bash
poetry run python -m pyscraper.sp_wrans convert-date-range --start-date 2024-01-15 --end-date 2024-02-28
```

### Update with latest questions
```bash
poetry run python -m pyscraper.sp_wrans update
```

The update command refreshes the current answer year. From January through March it also refreshes the previous answer year.

### Options

- Use `--force-refresh` to download fresh annual feeds instead of reading cached JSON. This is the default for `update`.
- Use `--verbose` to show progress and unresolved MSPs.

## Output

XML files are written to `parldata/scrapedxml/sp-written/` with filenames like `spwa2024-03-15.xml` (one file per answer date).
