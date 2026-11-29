# School guide data

The `/schools/` pages are generated from the two JSON files here by
`tools/build_schools.py`. Edit the data, never the generated HTML.

## Files

- `schools.json`: one entry per school (250, seeded from the app catalogue).
  It holds the facts that belong to the school: name, town, council, gender,
  type, Year 7 places, who can apply and the admissions URL. `exam_route`
  points to the test the school uses. `"publish": true` gives the school a page.
- `exam_routes.json`: one entry per test. A test shared by many schools (for
  example the Kent Test) is checked once and every school using it updates.
  It holds the test name, provider, format, subjects, qualifying score,
  familiarisation link and the dates for each entry year (`cycles`).

## A fact

```json
"year7_places": {
  "value": "150",
  "source": "https://…the page or PDF it came from…",
  "checked": "2026-11-29",
  "quote": "The Published Admissions Number (PAN) is 150.",
  "note": "optional extra line shown under the value"
}
```

A fact appears on a page only when it has a `value`, a `source` and a
`checked` date. If you can't confirm a fact, leave `value` as `null`: the
page leaves it out, and a section with nothing in it disappears. Values tagged
`"seed": "app"` were copied from the app catalogue and are not checked yet.

## Dates

Each route has `cycles`, one per September entry year:

```json
{"entry_year": 2028, "events": [
  {"event": "registration_closes", "value": "2027-06-25", "label": "Registration closes (4pm)", "source": "…", "checked": "…", "quote": "…"},
  {"event": "test", "value": "September 2027", "sort_date": "2027-09-01", "source": "…", "checked": "…", "quote": "…"}
]}
```

`event` is one of `open_day`, `registration_opens`, `registration_closes`,
`test`, `results`, `caf_deadline`, `offer_day`, `acceptance_deadline` or
`other`. A date is ISO (`2027-06-25`) when the source gives a day. When it
only gives a month or "early September", write that wording as `value` and
add a `sort_date`. The sort date is used for ordering only and never shown.
The page shows the latest entry year, plus the year before it as a reference.

## Test pages and school-only content

A route with `"page_slug"` gets its own page at `/11-plus-tests/<page_slug>/`
with the full test guide. Its schools' pages then carry only school facts and
link to it. A school whose test is its own (e.g. Reading) keeps the test guide
on the school page. Extra route fields: `glance` (labelled facts for the
table), `schools_list` (official list of schools using the test; add `"slug"`
to link a live page), `next_dates_note`, `faq_extra` (sourced Q&A).

Extra school fields: `stats` (labelled facts with `entry_year`, shown as a
table by year), `open_events` (dated events), `extra` (labelled facts),
`qualifying_score` and `test_name` (the school's own wording from its policy).

A school's own `qualifying_score` and `test_name` take priority over the
route's. Shared tests often have per-school wording ("Girls must...", "205 at
the Birmingham schools"), so never copy one school's pass mark onto a shared
route. On routes, `qualifying_applies_to` (list of councils) limits where the
route-wide pass mark is shown, and `"not_shared": true` stops the "other schools
that use this test" list for a route that is really one test per school.

Wording for tests outside England (used by the SEAG route for Northern Ireland):
`year_group` ("Year 8" instead of "Year 7"), `area_label` ("Council area"
instead of "Local authority"), `authority` (who runs admissions, for the "not
connected to" line), `aka` (e.g. "the transfer test") and `key_events` (which
event types appear in the key dates on school pages). A route with no
`qualifying_score` is described by its "results", not a "pass mark".

**Publish gate:** a school can only be published with name, admissions URL,
places, who gets a place, and at least one admissions figure or open event.
The build stops otherwise.

## Verifying facts

Read the source yourself before marking a fact checked. During the pilot, a
research agent reported admissions figures citing PDFs that turned out to be a
newsletter and a revision guide. Every published figure was then re-read from
the document text (`pdftotext`) or the live page. Several sites (kent.gov.uk,
some council PDFs) block automated fetching, so open those in a browser.

## Our own fields (not facts)

`area` (which hub page the school sits on), `region`, `short_name` (used where
the full name reads badly, e.g. "RGS High Wycombe's test"), and on routes
`exam_type` (`gl`, `cem`, `fsce`, `own` or `seag`, which picks the "how to
prepare" copy), `app_match` (which app subjects fit the test) and
`not_covered` (what the app doesn't teach, said plainly on the page).

## Commands

Run each from the `website/` folder:

```bash
python3 tools/check_school_data.py             # every missing, unverified or stale (>12 months) fact
python3 tools/check_school_data.py --published # only the schools with a live page
python3 tools/check_school_data.py --csv gaps.csv
python3 tools/build_schools.py                 # rebuild schools/ and sitemap.xml
python3 tools/build_schools.py --check         # fails if the pages are out of date
python3 -m http.server 8899                    # preview at http://localhost:8899/schools/
```

Rebuild after every data change and commit the data and the generated pages
together. Pages also mark dates as past or upcoming when they are built, so
rebuild every few weeks during the admissions season even if no data changed.

## Free sample papers (/11-plus-sample-papers/)

`sample_papers.json` defines the hub copy and each paper: its sections, timings and
`pick` rules (which question skills to draw from the app's bank). Our own questions
only, always "<test>-style", never "official" or "past paper".

```bash
python3 tools/pick_samples.py     # needs the app repo next door: fills ids, writes
                                  # sample_questions.json, sample_passages.json, assets/samples/*.png (NVR drawn like the app)
python3 tools/build_samples.py    # writes 11-plus-sample-papers/ and its sitemap entries
python3 tools/build_404.py        # 404.html in the site shell
```

Re-run all three builders (schools, samples, 404) after changing the header or
footer in subjects/index.html, which every generated page copies.

## The 11+ guide (`guide_facts.json`)

`/what-is-the-11-plus/` is built by `tools/build_guide.py`. Facts about a named test (who sets it, subjects, pass standard, dates) come from `exam_routes.json`; general facts (application deadline, offer day, appeals, standardised scores, FSCE and GL notes) live in `guide_facts.json`, each with `value`, `source`, `checked` and `quote`. Run `python3 tools/build_guide.py --verify` to re-fetch every source and confirm each quote is still there, then rebuild. The school and test counts on the page are computed from `schools.json`.

## Subject pages (`subject_pages.json`, `subject_facts.json`, `subject_examples.json`)

`/11-plus-maths/`, `/11-plus-english/`, `/11-plus-verbal-reasoning/` and `/11-plus-non-verbal-reasoning/` are built by `tools/build_subjects.py`.

- `subject_pages.json` is ours: the question types for each subject, what each asks, our tip, the Learn it lessons that teach it (the build fails on a title the app doesn't have), and which item in each test's sourced subject list is this subject.
- `subject_facts.json` holds GL Assessment's own descriptions (FAQ page and familiarisation booklets), each with `value`, `source`, `checked` and `quote`. Anything shown in quote marks uses the `quote` text. `python3 tools/build_subjects.py --verify` re-checks every quote.
- `subject_examples.json` is written by `python3 tools/pick_subject_examples.py` (needs the app repo next door): one approved question per type, never one already in a sample paper, plus question and lesson counts. NVR diagrams go to `assets/subject-examples/`. Look at every NVR picture after re-picking; set `hide_stem` on a type whose app stem just repeats the options.

Rebuild with `python3 tools/build_subjects.py`; `--check` fails if a page is stale.

## Test formats and timelines on school pages

Every school page shows its test's sourced format (provider, subjects, format) and a timeline for the latest entry year with dates: the test's own dates from `exam_routes.json` cycles, plus England's council application deadline (31 October) and national offer day (1 March, or the next working day) from `guide_facts.json`, added at build time by `with_national_dates()` in `tools/build_schools.py` where the route doesn't list its own. Northern Ireland (SEAG, Year 8) is left as it is. A page's title says "test dates" only when the test's own dates are shown.

Research for the 49 tests without a guide page was added 2026-11-29; each route's `notes` field starts "Research 2026-11-29" with what couldn't be confirmed. Approximate dates ("Mid-October 2026") carry a `sort_date` for ordering. To re-check quotes:

```bash
python3 tools/check_route_quotes.py                 # every route (HTML, PDF and Word sources)
python3 tools/check_route_quotes.py ROUTE_ID [...]  # some routes
```

"Found once punctuation is ignored" means the quote spans table cells; "wouldn't load" pages need checking in a browser.
