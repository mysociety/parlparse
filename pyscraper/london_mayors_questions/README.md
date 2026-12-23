# London Mayor's Questions

Scrapes questions put to the Mayor of London by the London Assembly, from
[london.gov.uk](https://www.london.gov.uk/who-we-are/what-london-assembly-does/questions-mayor/find-an-answer),
and turns them into TheyWorkForYou transcript XML.

```bash
python -m pyscraper.london_mayors_questions --help
```

## How questions are published

A question is published as soon as it is asked, but the answer arrives days or
months later — and in the meantime the page may carry a holding response
("officers are drafting a response"). So the scraper can't do a single pass over a date range and be done.

Instead it keeps a local cache and moves questions through it in stages:
discover that a question exists, download it, re-download it until it is really answered, and only then write it out.

## Running the scraper

Run `update` to discover the last seven days of questions, fetch
new pages and any unanswered pages due for a check, and update the XML.

```bash
poetry run python -m pyscraper.london_mayors_questions update
```

For historical discovery, supply inclusive meeting dates. Answers may
arrive much later, so the command also revisits older pending questions
and exports changed or missing daily files. Add `--force-refresh` to fetch
every question in the range again, including answered questions.

```bash
poetry run python -m pyscraper.london_mayors_questions convert-date-range --start-date 2024-06-01 --end-date 2024-06-30
```

Use `rebuild` for offline conversion. Its optional dates filter by answer date.

```bash
poetry run python -m pyscraper.london_mayors_questions rebuild --start-date 2024-06-01 --end-date 2024-06-30
```

The default output is `scrapedxml/london-mayors-questions/lmqsYYYY-MM-DD.xml`
under the configured parldata directory. Use `--outdir` to override it.
The scraper uses mysoc-validator's standard `<ques>` and `<reply>` elements.
Each question appears once per answer day, followed by its numbered replies.
The scraper validates the generated XML before replacing an existing file.

The London importer in TheyWorkForYou needs to read standard `<ques>` elements
before deployment.

## Cache and retries

Each slug has one entry in `cmpages/london_mayors_questions/questions.sqlite`
under the configured parldata directory. It records the downloaded page, the
next check and whether XML still needs writing. A holding response counts as
unanswered. Pending pages are checked daily, then weekly after 14 successful
checks. Run `poetry run python -m pyscraper.london_mayors_questions unanswered-count`
to see how many are pending or still awaiting download.

Both online commands wait at least five seconds between search requests and
one second between question requests. Use `--delay` to increase the interval
in seconds. Transient errors get up to three attempts with backoff. A long
Retry-After or repeated failures stop the run.

When a late answer arrives, the scraper regenerates the complete file for
that answer date, including other questions already cached for the day.
If export fails, the next run retries it. Use `rebuild` after changing the
XML conversion or membership data.
