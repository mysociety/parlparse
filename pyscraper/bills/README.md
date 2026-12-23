# Bills

The daily job in `scripts/dailyupdate` refreshes the UK and Scottish Parliament
bill lists. To run it manually from the repository root, use

```sh
poetry run python -m pyscraper.bills update
```

The default output directory is `parldata/scrapedjson/bills/`. Use
`--output PATH` on either command to work in a separate directory.

- `uk.json` contains the UK Bills API records from all pages.
- `scotland.json` contains Scottish bills, stages and sessions.
- `bills.parquet` is the combined lookup for twfy-votes. The intended public
  path is `/pwdata/scrapedjson/bills/bills.parquet`.

Once both JSON files exist, refresh one source or rebuild offline with

```sh
poetry run python -m pyscraper.bills update --chamber uk
poetry run python -m pyscraper.bills update --chamber scotland
poetry run python -m pyscraper.bills parquet
```

The lookup has one row per `(chamber, id)`, with the original `title`,
parliamentary `url` and nullable `last_update` timestamp. Rows are newest first,
with undated bills last. Votes keeps the first match for a normalised title.

For `uk`, the timestamp comes from the Bills API. For `scotland`, the first
dated stage determines the session in the URL and the latest determines the
timestamp. Null and year-one placeholder dates are ignored. Bills without a
dated stage use the latest session by start date.

A failed download or validation leaves the previous lookup in place. The
scraper replaces the Parquet file atomically after writing the source files.
