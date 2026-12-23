# Senedd written questions

The scraper searches [the Record](https://record.senedd.wales/Search/?type=7)
and writes English and Welsh TheyWorkForYou XML. It uses the same parldata
directory as the Scottish written questions scraper.

## Running the scraper

Search the last four weeks and revisit outstanding questions.

```sh
poetry run python -m pyscraper.senedd_wrans update
```

For a backfill, specify an inclusive range of **scheduled answer dates**.
This is what the Record filters on. A question may be answered earlier,
later or never. For example, [WQ94874](https://record.senedd.wales/WrittenQuestion/94874)
appears in the search for 14 November 2024 and in the XML for 19 November.

```sh
poetry run python -m pyscraper.senedd_wrans convert-date-range --start-date 2024-11-14 --end-date 2024-11-14
```

The date range controls discovery. To cover a historical period, include
surrounding scheduled dates and keep the same cache between runs.
`scripts/updatedaterange-parse` runs this command during regular updates.
Add `--force-refresh` to re-fetch completed entries in the search window,
for example to pick up corrections.

Rebuild the XML from the local cache without making HTTP requests.

```sh
poetry run python -m pyscraper.senedd_wrans rebuild
```

## Request pacing

The scraper makes one request at a time. After the first request it waits
at least 0.5 seconds plus up to 0.25 seconds of random jitter. Use
`--delay` on either network command to change the minimum in seconds.
For example, a slower backfill can use the following command.

```sh
poetry run python -m pyscraper.senedd_wrans convert-date-range --start-date 2024-11-01 --end-date 2024-11-30 --delay 2
```

Timeouts, transient connection failures, HTTP 408, 429 and 5xx responses
trigger up to two retries. The scraper waits at least 2 then 4 seconds,
respecting longer configured delays and `Retry-After` values in seconds
or HTTP date format. It stops after three failed attempts or if the
server requests more than five minutes. In the latter case, wait for
the reported interval before restarting.

## Discovery and retries

The [SeeMore endpoint](https://record.senedd.wales/Search/SeeMore?Type=7)
returns HTML snippets in JSON. The scraper checks the displayed and total
counts because the final page can still set `MoreToShow`. Searches reaching
the 100-result cap are split by date, then by member if a single day hits
the cap. A capped member search or inconsistent pagination raises an error.

The SQLite cache at `cmpages/senedd_wrans/questions.sqlite` stores discovered
numbers and the published question and answer HTML. Keep it with the output.
The scraper checks pending questions at most once per calendar day, even
outside the requested window and during `--force-refresh`. After 14 pending
checks it switches to weekly checks. Network errors do not count as checks.
An English page needs both a dated answer heading and a non-empty answer
before the scraper requests Welsh. If the Welsh answer is pending, the next
check can reuse the English page. Both versions must agree on the reference,
member ID and answer date before either is exported.

An isolated detail error is logged and the run continues, returning a
nonzero exit status after writing available results. Three consecutive
question failures stop the run. Each processed question is saved to SQLite
before the next one starts. After a stop, rerun the same range to resume
or use `rebuild` to export saved answers offline. A refresh that loses an existing answer or changes its date
is reported for review and leaves the previous pair intact.

## Output

Each file contains all cached complete questions for its actual answer date,
in numeric order. The two language versions have parallel IDs, for example
`uk.org.publicwhip/senedd-wrans/cy/2024-11-19.WQ94874.q0`.

- `scrapedxml/senedd-written/en/seneddwa2024-11-19.xml`
- `scrapedxml/senedd-written/cy/seneddwa2024-11-19.xml`

The scraper preserves each page's text. The [Welsh version of WQ95000](https://cofnod.senedd.cymru/WrittenQuestion/95000),
for example, contains an English answer. The member UID identifies the
questioner in Popolo. Replies use the published office as the speaker and
`person_id="unknown"` because the Record gives the office without a member ID.
