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
