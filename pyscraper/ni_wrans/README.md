# Northern Ireland Assembly written answers

Use the Assembly's [answered-in-range service](https://data.niassembly.gov.uk/questions.asmx?op=GetQuestionsForWrittenAnswer_AnsweredInRange)
to produce daily TheyWorkForYou XML. The dates below are inclusive local
answer dates, independent of when the question was tabled or due.

## Commands

Fetch a range. Add `--force-refresh` to replace existing API snapshots.

```sh
poetry run python -m pyscraper.ni_wrans convert-date-range --start-date 2024-06-01 --end-date 2024-06-30
```

Refresh the last 28 days, including today, to collect corrections.

```sh
poetry run python -m pyscraper.ni_wrans update
```

Regenerate all cached dates offline.

```sh
poetry run python -m pyscraper.ni_wrans rebuild
```

Network commands accept `--delay` in seconds. Requests are sequential and
default to a half-second minimum pause plus jitter. A long Retry-After
or three failed transient attempts stops the run. Retry the same range
after the requested interval to reuse the data already collected.

## Cache and corrections

Ranges are split at month boundaries. The scraper saves validated raw
responses to `cmpages/ni_wrans/YYYY-MM-DD_YYYY-MM-DD.json`. For overlapping
windows, the most recently modified file covering each day wins. Preserve
file modification times when copying the cache. A null QuestionsList is a
valid empty response. Empty dates produce no XML. An empty response for an
existing file raises an error and leaves that file intact for review.

Repeated document IDs can indicate a joint office or a revised answer.
Identical replies for the same question and office appear once. When
texts differ the scraper checks the published [AIMS print view](https://aims.niassembly.gov.uk/questions/printquestionsummary.aspx?docid=395108).
The separate AnswerHtml link can still serve the original answer.
Unresolved revisions block replacement of that day's file and cause a
nonzero exit. Other valid days can still be written. Rerun the affected
range online to recover missing details.

Likely tables, lists, links and attachments also trigger a print request.
Only matching content is used. Unambiguous replies fall back to plain
text when formatting is unavailable, so some paragraph breaks may be lost.
Keep `cmpages/ni_wrans/details.sqlite` alongside the response files.
It stores matching print HTML with the document's reference and candidate
texts. A change to the candidates invalidates that selection.

## Output and attribution

Files such as `scrapedxml/ni-written/niwa2024-06-04.xml` group questions by
department. The public reference is in `qnum`. The numeric document ID
identifies the question and reply, for example
`uk.org.publicwhip/ni-wrans/2024-06-04.395108.q0` and the matching `.r0`.

Tablers are resolved by Assembly ID, then by name on the tabling date.
Replies use the office and `person_id="unknown"`. The supplied minister ID
can reflect who held office at tabling rather than at answer time.

Keep both AQW and AQO entries classified as written answers by the API.
Some AQO references also appear in Hansard, including AQO 640/22-27 on
24 June 2024. Treat the written answer and the debate as separate records.

This output is separate from `scrapedxml/ni/` for debates. The downstream
[TheyWorkForYou importer](https://github.com/mysociety/theyworkforyou/blob/master/scripts/xml2db.pl)
needs a dedicated written-answer route before publication. Confirm the
output directory, filename and ID prefix when adding that route.
