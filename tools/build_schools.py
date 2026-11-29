#!/usr/bin/env python3
"""Build the school pages from data/schools.json and data/exam_routes.json.

Usage:
    python3 tools/build_schools.py            # write schools/ and refresh sitemap.xml
    python3 tools/build_schools.py --check    # exit 1 if the committed pages are out of date
    python3 tools/build_schools.py --today 2027-01-15   # pretend it's another day

Writes plain HTML that GitHub Pages serves as-is (the site has no build step):
    /schools/                       index of every published school, by region
    /schools/<area>/                one hub per area (council, or wider region)
    /schools/<slug>/                one page per school with "publish": true

The rule that matters: a fact is shown only when it has a value, a source URL
and a checked date. Anything else stays off the page, and a section with
nothing to show is left out entirely.

Standard library only. The header, nav and footer are copied from
subjects/index.html at build time, so the school pages always match the site.
"""
import datetime as dt
import html
import json
import re
import sys
from collections import OrderedDict, defaultdict
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "schools"
SITE = "https://11testcoach.co.uk"
SHELL_SOURCE = ROOT / "subjects" / "index.html"
APP_STORE = "https://apps.apple.com/app/apple-store/id6782715811?pt=128520847&ct=web-schools&mt=8"

SUBJECT_LABELS = {
    "english": "English",
    "maths": "maths",
    "verbalReasoning": "verbal reasoning",
    "nonVerbalReasoning": "non-verbal reasoning",
}
# What the app teaches, so the prep section never promises the rest.
APP_SUBJECTS = {"english", "maths", "verbalReasoning", "nonVerbalReasoning"}
APP_SUBJECT_COPY = {
    "maths": "42 Maths lessons and thousands of questions, from place value to multi-step problems",
    "english": "28 English lessons plus comprehension passages, spelling, punctuation and grammar",
    "verbalReasoning": "21 Verbal Reasoning lessons covering the common question types",
    "nonVerbalReasoning": "23 Non-Verbal Reasoning lessons with picture puzzles to practise",
}

EVENT_LABELS = {
    "open_day": "Open day",
    "registration_opens": "Registration opens",
    "registration_closes": "Registration closes",
    "test": "Test day",
    "results": "Test results sent to parents",
    "caf_deadline": "Deadline to name the school on your council application",
    "offer_day": "National offer day",
    "acceptance_deadline": "Deadline to accept an offer",
}
EVENT_ORDER = list(EVENT_LABELS)

GENDER_LABELS = {"boys": "Boys", "girls": "Girls", "co-ed": "Co-ed"}
TYPE_LABELS = {
    "grammar": "Grammar school",
    "partially selective": "Partially selective school",
    "independent": "Independent school",
}

# "How to prepare" copy per test type. Kept general on purpose: the specifics
# (papers, timings, subjects) come from the sourced route data, never from here.
PREP_COPY = {
    "gl": [
        "The test is written by GL Assessment. GL 11+ papers are usually multiple choice, "
        "answered on a separate answer sheet, with each section timed. Practising with an answer "
        "sheet and a clock matters as much as knowing the content.",
    ],
    "cem": [
        "The test is written by CEM (Cambridge). CEM-style papers mix subjects together and "
        "change format from year to year, so broad skills, vocabulary and working at speed "
        "matter more than practising one paper layout.",
    ],
    "fsce": [
        "The test is written by FSCE, a smaller provider. There are no commercial practice papers "
        "for FSCE tests, so the school's own familiarisation materials are the best guide to the "
        "format. Read them together, then practise the underlying skills rather than one paper style.",
    ],
    "own": [
        "The school sets its own test, so its own familiarisation materials are the best guide to "
        "the format. Practise the underlying skills rather than one publisher's paper style.",
    ],
    "seag": [
        "The SEAG assessment is English and maths only, with no verbal or non-verbal reasoning. "
        "Focus practice on those two subjects and on working through a full paper in the time allowed.",
    ],
}
PREP_GENERAL = [
    "Start little and often: 15 to 20 minutes most days beats a long session at the weekend.",
    "Find the weak topics early, teach those first, then practise until they stick.",
    "In the last few months, add full timed mock tests so test day feels familiar.",
]


# ---------------------------------------------------------------- facts

def ok(fact):
    """True when a fact may be shown: a value, a source URL and a checked date."""
    return (isinstance(fact, dict) and fact.get("value") not in (None, "", [])
            and bool(fact.get("source")) and bool(fact.get("checked")))


def val(fact):
    return fact["value"] if ok(fact) else None


def esc(text):
    return html.escape(str(text), quote=True)


def parse_date(text):
    return dt.date.fromisoformat(text)


def fmt_date(text):
    d = parse_date(text)
    return f"{d.strftime('%A')} {d.day} {d.strftime('%B %Y')}"


def fmt_short(text):
    d = parse_date(text)
    return f"{d.day} {d.strftime('%B %Y')}"


def possessive(name):
    return name + ("'" if name.endswith("s") else "'s")


def domain(url):
    return urlparse(url).netloc.removeprefix("www.")


def short_url(url, limit=80):
    """Readable link text for a source: host and path, no scheme."""
    u = urlparse(url)
    text = domain(url) + u.path.rstrip("/") + (f"?{u.query}" if u.query else "")
    if len(text) <= limit:
        return text
    last = u.path.rstrip("/").rsplit("/", 1)[-1] + (f"?{u.query}" if u.query else "")
    return f"{domain(url)}/…/{last}"[:limit]


def is_iso(text):
    return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(text)))


def event_date(e):
    """Exact dates sort and age by themselves; approximate ones ("Early September
    2027") carry a sort_date that is only ever used for ordering and past/future."""
    return parse_date(e["value"] if is_iso(e["value"]) else e["sort_date"])


def event_label(e):
    return e.get("label") or EVENT_LABELS.get(e["event"], e["event"])


def event_when(e, short=False):
    if not is_iso(e["value"]):
        return e["value"]
    return fmt_short(e["value"]) if short else fmt_date(e["value"])


def in_sentence(name):
    """Lower-case a subject's first letter for use mid-sentence, keeping proper nouns."""
    keep = ("English", "Key Stage", "Year ")
    return name if name.startswith(keep) else name[:1].lower() + name[1:]


def subject_list(names):
    names = list(names)
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


class Sources:
    """Collects every fact shown on a page so the page can list its sources."""

    def __init__(self):
        self.items = OrderedDict()

    def use(self, label, fact):
        if ok(fact):
            self.items.setdefault(fact["source"], {"labels": [], "checked": fact["checked"]})
            entry = self.items[fact["source"]]
            if label not in entry["labels"]:
                entry["labels"].append(label)
            entry["checked"] = max(entry["checked"], fact["checked"])
        return val(fact)

    def latest(self):
        return max((e["checked"] for e in self.items.values()), default=None)


# ---------------------------------------------------------------- data

def load():
    schools = json.loads((DATA / "schools.json").read_text())
    routes = {r["id"]: r for r in json.loads((DATA / "exam_routes.json").read_text())}
    slugs = set()
    for s in schools:
        assert s["slug"] not in slugs, f"duplicate slug {s['slug']}"
        slugs.add(s["slug"])
        assert s["exam_route"] in routes, f"{s['slug']}: unknown exam_route {s['exam_route']}"
        if s.get("publish"):
            for key in ("name", "official_admissions_url"):
                assert ok(s[key]), f"{s['slug']} is published but '{key}' is unverified"
    areas = {s["area"]["slug"] for s in schools}
    clash = areas & slugs
    assert not clash, f"area and school slugs clash: {clash}"
    return schools, routes


def cycles_to_show(route):
    """(main, previous): the latest entry year with any sourced date, and the year
    before it as a reference (dates tend to repeat). Either may be None."""
    cycles = sorted((c for c in route.get("cycles", []) if any(ok(e) for e in c["events"])),
                    key=lambda c: c["entry_year"])
    if not cycles:
        return None, None
    return cycles[-1], (cycles[-2] if len(cycles) > 1 else None)


def cycle_note(main, today):
    """A plain warning when the test date isn't known exactly or has passed."""
    tests = [e for e in sorted_events(main) if e["event"] == "test"]
    y = main["entry_year"]
    if not tests:
        return (f"The test date for September {y} entry hasn't been published yet. "
                "The dates below are the ones that have been.")
    if not any(is_iso(e["value"]) for e in tests):
        return (f"Only an approximate test date has been published for September {y} entry so far. "
                "We'll add the exact date once it's announced.")
    if all(event_date(e) < today for e in tests):
        return (f"The test for September {y} entry has taken place. We haven't found published "
                f"test dates for September {y + 1} entry yet, so check the official admissions page.")
    return None


def sorted_events(cycle):
    def key(e):
        return (event_date(e), EVENT_ORDER.index(e["event"]) if e["event"] in EVENT_ORDER else 99)
    return sorted((e for e in cycle["events"] if ok(e)), key=key)


def date_list(events, today):
    return "\n".join(
        f'        <li class="{"is-past" if event_date(e) < today else "is-next"}">'
        + (f'<time datetime="{e["value"]}">{event_when(e)}</time>' if is_iso(e["value"])
           else f'<time>{esc(e["value"])}</time>')
        + f'<span>{esc(event_label(e))}</span></li>' for e in events)


# ---------------------------------------------------------------- page shell

def read_shell():
    page = SHELL_SOURCE.read_text()
    header = re.search(r"<header>.*?</header>", page, re.S).group(0)
    footer = re.search(r"<footer>.*?</footer>", page, re.S).group(0)
    analytics = re.search(r"<!-- Anonymous visitor counting\..*?/analytics\.js\" defer></script>",
                          page, re.S).group(0)
    return header, footer, analytics


STICKY = f"""<a class="sticky-cta" href="{esc(APP_STORE)}" aria-label="Download on the App Store: try everything free for 7 days">
  <img class="sticky-cta-taco" src="/assets/taco-wave-sm.webp" alt="" aria-hidden="true" width="46" height="61">
  <span class="sticky-cta-text"><b>Free for 7 days</b><small>Cancel any time</small></span>
  <span class="sticky-cta-go">Download</span>
</a>
<script>
  (function () {{
    var bar = document.querySelector('.sticky-cta');
    if (!bar) return;
    function update() {{ bar.classList.toggle('is-visible', window.scrollY > 320); }}
    window.addEventListener('scroll', update, {{ passive: true }});
    window.addEventListener('resize', update);
    update();
  }})();
</script>"""


def page(shell, *, title, description, path, body, jsonld):
    header, footer, analytics = shell
    url = SITE + path
    ld = "\n".join(
        '<script type="application/ld+json">\n'
        + json.dumps(block, indent=1, ensure_ascii=False).replace("</", "<\\/")
        + "\n</script>" for block in jsonld)
    return f"""<!DOCTYPE html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="stylesheet" href="/style.css">
<link rel="icon" href="/assets/favicon-96.png" type="image/png">
<meta name="theme-color" content="#F7FAFF">
<link rel="canonical" href="{url}">
<meta property="og:type" content="article">
<meta property="og:site_name" content="11+ Test Coach">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{SITE}/assets/og-card.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="11+ Test Coach: a lesson screen and the child's home screen next to the headline They learn it first, then they practise">
<meta name="twitter:card" content="summary_large_image">
{analytics}
{ld}
</head>
<body>

{header}

<main>
  <div class="wrap sch">
{body}
  </div>
{STICKY}
</main>

{footer}

</body>
</html>
"""


def crumbs(trail):
    """trail: [(name, path or None)]. Returns (html, BreadcrumbList JSON-LD)."""
    parts = []
    for i, (name, path) in enumerate(trail):
        if path and i < len(trail) - 1:
            parts.append(f'<li><a href="{path}">{esc(name)}</a></li>')
        else:
            parts.append(f'<li aria-current="page">{esc(name)}</li>')
    nav = f'<nav class="sch-crumbs" aria-label="Breadcrumb"><ol>{"".join(parts)}</ol></nav>'
    ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": name, "item": SITE + (path or "")}
            for i, (name, path) in enumerate(trail)
        ],
    }
    return nav, ld


def cta_block(heading, line):
    return f"""    <section class="sch-cta" id="cta">
      <div class="cta">
        <img src="/assets/taco-wave-sm.webp" alt="Taco the hamster waving" width="120" height="159" loading="lazy">
        <h2>{esc(heading)}</h2>
        <p>{line}</p>
        <a class="store-badge" href="{esc(APP_STORE)}"><img src="/assets/app-store-badge.svg" alt="Download on the App Store" width="156" height="52"></a>
        <p class="sch-cta-small">Monthly plan: 7 days free, then £16.99 a month. Cancel any time in the App&nbsp;Store.</p>
      </div>
    </section>"""


def school_card(s):
    bits = [b for b in (val(s["town"]),
                        GENDER_LABELS.get(val(s["gender"]) or "", ""),
                        TYPE_LABELS.get(val(s["school_type"]) or "", "")) if b]
    return (f'<a class="sch-card" href="/schools/{s["slug"]}/"><b>{esc(val(s["name"]))}</b>'
            f'<span>{esc(" · ".join(bits))}</span></a>')


# ---------------------------------------------------------------- school page

def build_school(s, route, ctx, shell, today):
    src = Sources()
    name = src.use("School name", s["name"])
    town = src.use("Town", s["town"])
    council = src.use("Local authority", s["local_authority"])
    gender = src.use("Admits", s["gender"])
    stype = src.use("School type", s["school_type"])
    places = src.use("Year 7 places", s["year7_places"])
    eligibility = src.use("Who can apply", s["eligibility"])
    admissions = src.use("Official admissions page", s["official_admissions_url"])

    test_name = src.use("Test name", route["name"])
    provider = src.use("Test provider", route["provider"])
    exam_type = val(route["exam_type"])
    fmt = src.use("Test format", route["format"])
    subjects = src.use("Subjects tested", route["subjects"]) or []
    qualifying = src.use("Qualifying score", route["qualifying_score"])
    familiar = src.use("Familiarisation materials", route["familiarisation_url"])
    # Our judgement of which app subjects fit this test, not a sourced fact.
    app_match = [x for x in route.get("app_match", []) if x in APP_SUBJECTS]
    app_names = subject_list(SUBJECT_LABELS[x] for x in app_match)
    not_covered = route.get("not_covered")

    cycle, previous = cycles_to_show(route)
    area = s["area"]
    trail = [("Home", "/"), ("Schools", "/schools/"),
             (area["name"], f"/schools/{area['slug']}/"), (name, f"/schools/{s['slug']}/")]
    crumb_html, crumb_ld = crumbs(trail)
    faq = []
    out = [f"    {crumb_html}"]

    # ---- head
    facts_line = " · ".join(b for b in (
        town, GENDER_LABELS.get(gender or ""), TYPE_LABELS.get(stype or "", stype)) if b)
    intro = [f"{esc(name)} selects pupils with an 11+ test"
             + (f": the <b>{esc(test_name)}</b>" if test_name else "") + "."]
    if places:
        intro.append(f"Year&nbsp;7 places: {esc(places)}.")
    out.append(f"""    <section class="page-head sch-head">
      <div class="kicker">11+ school guide</div>
      <h1 class="section-title">{esc(name)} 11+ exam</h1>
      {f'<p class="sch-facts">{esc(facts_line)}</p>' if facts_line else ''}
      <p class="section-sub">{' '.join(intro)}</p>
      <p class="sch-checked">Last checked {fmt_short(src.latest())} against the official sources listed at the bottom of this page.</p>
    </section>""")

    # ---- exam overview
    rows = []
    if test_name:
        rows.append(("Test", esc(test_name)))
    if provider:
        rows.append(("Written by", esc(provider)))
    if subjects:
        rows.append(("Covers", esc(subject_list(subjects))))
    if fmt:
        rows.append(("Format", esc(fmt)))
    if qualifying:
        rows.append(("Qualifying score", esc(qualifying)))
    if places:
        note = s["year7_places"].get("note")
        rows.append(("Year 7 places", esc(places) + (f'<small>{esc(note)}</small>' if note else "")))
    if council:
        rows.append(("Local authority", esc(council)))
    if rows:
        dl = "\n".join(f"        <div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in rows)
        out.append(f"""    <section class="sch-sec" id="exam">
      <h2>The exam at a glance</h2>
      <dl class="sch-dl">
{dl}
      </dl>
    </section>""")

    # ---- key dates
    if cycle:
        events = sorted_events(cycle)
        for e in events:
            src.use(event_label(e), e)
        note = cycle_note(cycle, today)
        ref = ""
        if previous:
            prev_events = sorted_events(previous)
            for e in prev_events:
                src.use(event_label(e), e)
            ref = (f'\n      <details class="sch-prev">\n        <summary>Last year\'s dates (September '
                   f'{previous["entry_year"]} entry), for reference</summary>\n'
                   f'        <ol class="sch-dates">\n{date_list(prev_events, today)}\n        </ol>\n      </details>')
        out.append(f"""    <section class="sch-sec" id="dates">
      <h2>Key dates for September {cycle['entry_year']} entry</h2>
      {f'<p class="sch-note">{esc(note)}</p>' if note else ''}
      <ol class="sch-dates">
{date_list(events, today)}
      </ol>{ref}
      <p class="sch-small">Dates can change. Always confirm them on the official admissions page before you plan around them.</p>
    </section>""")

        def test_answer(cyc):
            tests = [e for e in sorted_events(cyc) if e["event"] == "test"]
            if not tests:
                return None
            past = all(event_date(e) < today for e in tests)
            parts = [event_when(e, short=True) + (f" ({event_label(e).lower()})" if len(tests) > 1 else "")
                     for e in tests]
            verb = "was" if past else ("is expected in" if not any(is_iso(e["value"]) for e in tests) else "is on")
            return f"For September {cyc['entry_year']} entry the test {verb} {'; '.join(parts)}."
        answers = [a for a in (test_answer(cycle), previous and test_answer(previous)) if a]
        if answers:
            faq.append((f"When is the 11+ test for {name}?", " ".join(answers)
                        + " Check the official admissions page for any change."))
        regs = [e for e in events if e["event"] in ("registration_opens", "registration_closes")]
        if regs:
            faq.append((f"When is 11+ registration for {name}?",
                        f"For September {cycle['entry_year']} entry: "
                        + " ".join(f"{event_label(e)}: {event_when(e, short=True)}." for e in regs)))

    # ---- what the test covers
    if subjects:
        lis = "".join(f"<li>{esc(x)}</li>" for x in subjects)
        out.append(f"""    <section class="sch-sec" id="covers">
      <h2>What the test covers</h2>
      <ul class="sch-chips">{lis}</ul>
    </section>""")
        faq.append((f"What is in the 11+ test for {name}?",
                    f"{subject_list(subjects)}." + (f" {fmt}" if fmt else "")))

    # ---- how to prepare
    prep = list(PREP_COPY.get(exam_type, []))
    if familiar:
        prep.append(f'The official familiarisation materials are <a href="{esc(familiar)}" rel="noopener">here</a>. '
                    "Go through them with your child so the format holds no surprises.")
    app_lines = [APP_SUBJECT_COPY[x] for x in app_match]
    app_html = ""
    if app_lines:
        app_html = ("      <div class=\"sch-app\">\n        <h3>Where 11+ Test Coach helps</h3>\n        <ul>"
                    + "".join(f"<li>{esc(l)}.</li>" for l in app_lines)
                    + "<li>Timed mock tests, and Taco's hints that point at the method without giving away the answer.</li>"
                    + "</ul>\n")
        if not_covered:
            app_html += (f"        <p>The app doesn't cover {esc(not_covered)}, so plan "
                         "separate practice for that part of the test.</p>\n")
        app_html += "      </div>"
    paras = "\n".join(f"      <p>{p if '<a ' in p else esc(p)}</p>" for p in prep)
    general = "".join(f"<li>{esc(p)}</li>" for p in PREP_GENERAL)
    out.append(f"""    <section class="sch-sec" id="prepare">
      <h2>How to prepare</h2>
{paras}
      <ul class="sch-list">{general}</ul>
{app_html}
    </section>""")

    # ---- eligibility
    if eligibility:
        out.append(f"""    <section class="sch-sec" id="eligibility">
      <h2>Who can apply</h2>
      <p>{esc(eligibility)}</p>
    </section>""")
        faq.append((f"Who can apply to {name}?", eligibility))
    if places:
        faq.append((f"How many Year 7 places does {name} have?",
                    f"{places[:1].upper() + places[1:]}." + (f" {s['year7_places']['note']}" if s['year7_places'].get('note') else "")))
    if qualifying:
        faq.append((f"What score does my child need for {name}?", qualifying
                    if not qualifying[:1].isdigit() else f"The qualifying score is {qualifying}."))
    faq.append((f"How can my child prepare for the 11+ for {name}?",
                " ".join(PREP_COPY.get(exam_type, [])[:1]) + " "
                + "Short, regular practice works best: find the weak topics early, teach them, then "
                "practise and finish with timed mock tests. 11+ Test Coach has lessons, practice and mock "
                "tests for " + (app_names or "maths, English, verbal and non-verbal reasoning")
                + ", with a 7-day free trial."))

    # ---- FAQ
    faq_html = "\n".join(f"        <details>\n          <summary>{esc(q)}</summary>\n          <p>{esc(a)}</p>\n        </details>"
                         for q, a in faq)
    out.append(f"""    <section class="sch-sec" id="faq">
      <h2>Questions parents ask</h2>
      <div class="faq">
{faq_html}
      </div>
    </section>""")

    # ---- official link
    out.append(f"""    <section class="sch-sec sch-official">
      <h2>Official admissions information</h2>
      <p>The school's own admissions page has the full policy, the forms and any changes to dates.</p>
      <a class="btn ghost" href="{esc(admissions)}" rel="noopener">{esc(name)} admissions ({esc(domain(admissions))})</a>
    </section>""")

    # ---- call to action
    # short_name is our own wording (e.g. "RGS High Wycombe"), used only where the
    # full official name reads badly, like a possessive.
    out.append(cta_block(f"Practise for {possessive(s.get('short_name') or name)} test",
                         "Short lessons that teach each topic, then exam-style practice and timed mocks"
                         + (f" in {esc(app_names)}" if app_names else "")
                         + ". <b>7-day free trial.</b>"))

    # ---- related schools
    same_area = [x for x in ctx["by_area"][area["slug"]] if x["slug"] != s["slug"]]
    same_route = [x for x in ctx["by_route"][s["exam_route"]]
                  if x["slug"] != s["slug"] and x["area"]["slug"] != area["slug"]]
    rel = []
    if same_area:
        rel.append(f'      <h3>Other schools in {esc(area["name"])}</h3>\n      <div class="sch-cards">'
                   + "".join(school_card(x) for x in same_area) + "</div>")
    if same_route:
        rel.append(f'      <h3>Other schools that use the {esc(test_name or "same test")}</h3>\n      <div class="sch-cards">'
                   + "".join(school_card(x) for x in same_route) + "</div>")
    rel.append(f'      <p class="sch-small"><a href="/schools/{area["slug"]}/">All 11+ schools in {esc(area["name"])}</a> · '
               '<a href="/schools/">All schools</a></p>')
    out.append('    <section class="sch-sec" id="related">\n      <h2>Related schools</h2>\n'
               + "\n".join(rel) + "\n    </section>")

    # ---- sources + disclaimer
    srcs = "\n".join(
        f'        <li><a href="{esc(u)}" rel="noopener nofollow">{esc(short_url(u))}</a>: {esc(", ".join(e["labels"]))}'
        f' <span>(checked {fmt_short(e["checked"])})</span></li>'
        for u, e in src.items.items())
    out.append(f"""    <section class="sch-sec sch-sources">
      <h2>Sources</h2>
      <ol>
{srcs}
      </ol>
      <p class="sch-small">11+ Test Coach is an independent practice app. We are not connected to {esc(name)}, the test provider or the local council. We only show facts we have checked against an official source. If something has changed, please tell us at <a href="mailto:help@11testcoach.co.uk">help@11testcoach.co.uk</a>.</p>
    </section>""")

    # ---- meta
    # Search results cut titles at roughly 60 characters: take the fullest that fits.
    title = next(c for c in (f"{name} 11+ exam: test dates, subjects and places | 11+ Test Coach",
                             f"{name} 11+ exam: test dates and subjects | 11+ Test Coach",
                             f"{name} 11+ exam: test dates and subjects",
                             f"{name} 11+ exam guide", f"{name} 11+")
                 if len(c) <= 65 or c == f"{name} 11+")
    desc_bits = [f"{name} 11+ guide"]
    if test_name:
        desc_bits.append(f"the {test_name}")
    if subjects:
        desc_bits.append("what it covers")
    if cycle:
        desc_bits.append(f"key dates for {cycle['entry_year']} entry")
    if places and places.isdigit():
        desc_bits.append(f"{places} Year 7 places")
    description = desc_bits[0] + ": " + ", ".join(desc_bits[1:]) + ", and how to prepare."
    while len(description) > 158 and len(desc_bits) > 2:
        desc_bits.pop()
        description = desc_bits[0] + ": " + ", ".join(desc_bits[1:]) + ", and how to prepare."

    school_ld = {"@type": "School", "name": name,
                 "url": admissions,
                 "address": {"@type": "PostalAddress", "addressCountry": "GB",
                             **({"addressLocality": town} if town else {}),
                             **({"addressRegion": council} if council else {})}}
    jsonld = [
        {"@context": "https://schema.org", "@type": "WebPage",
         "name": title, "url": f"{SITE}/schools/{s['slug']}/", "description": description,
         "dateModified": src.latest(), "inLanguage": "en-GB",
         "isPartOf": {"@type": "WebSite", "name": "11+ Test Coach", "url": SITE + "/"},
         "about": school_ld},
        crumb_ld,
        {"@context": "https://schema.org", "@type": "FAQPage",
         "mainEntity": [{"@type": "Question", "name": q,
                         "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]},
    ]
    return page(shell, title=title, description=description, path=f"/schools/{s['slug']}/",
                body="\n\n".join(out), jsonld=jsonld), src.latest()


# ---------------------------------------------------------------- hubs

def build_area(area, schools, region, siblings, routes, shell, today):
    trail = [("Home", "/"), ("Schools", "/schools/"), (area["name"], f"/schools/{area['slug']}/")]
    crumb_html, crumb_ld = crumbs(trail)
    route_ids = {s["exam_route"] for s in schools}
    shared = routes[next(iter(route_ids))] if len(route_ids) == 1 else None
    out = [f"    {crumb_html}",
           f"""    <section class="page-head sch-head">
      <div class="kicker">11+ schools</div>
      <h1 class="section-title">11+ schools in {esc(area['name'])}</h1>
      <p class="section-sub">Exam guides for the grammar and selective schools in {esc(area['name'])}: which test each one uses, what it covers, the key dates and how to prepare.</p>
    </section>"""]
    if shared and ok(shared["name"]):
        cycle, _ = cycles_to_show(shared)
        dates = ""
        if cycle:
            note = cycle_note(cycle, today)
            dates = ((f'<p class="sch-note">{esc(note)}</p>\n' if note else "")
                     + f'      <ol class="sch-dates">\n{date_list(sorted_events(cycle), today)}\n      </ol>')
        out.append(f"""    <section class="sch-sec">
      <h2>The {esc(val(shared['name']))}</h2>
      <p>{'Every school below uses' if len(schools) > 1 else 'The school below uses'} this test{f", which covers {esc(subject_list(in_sentence(x) for x in val(shared['subjects'])))}" if ok(shared['subjects']) else ''}. The school {'pages have' if len(schools) > 1 else 'page has'} the details{f'. The dates below are for September {cycle["entry_year"]} entry' if cycle else ''}.</p>
      {dates}
    </section>""")
    out.append('    <section class="sch-sec">\n      <h2>Schools</h2>\n      <div class="sch-cards">'
               + "".join(school_card(s) for s in schools) + "</div>\n    </section>")
    if siblings:
        out.append(f'    <section class="sch-sec">\n      <h2>Also in {esc(region)}</h2>\n      <p class="sch-links">'
                   + " · ".join(f'<a href="/schools/{a["slug"]}/">{esc(a["name"])}</a>' for a in siblings)
                   + "</p>\n    </section>")
    out.append(cta_block("Practise for the 11+ with Taco",
                         "Short lessons that teach each topic, then exam-style practice and timed mocks in "
                         "maths, English, verbal and non-verbal reasoning. <b>7-day free trial.</b>"))
    title = f"11+ schools in {area['name']}: tests, dates and places | 11+ Test Coach"
    description = (f"11+ guides for grammar and selective schools in {area['name']}: "
                   + ", ".join(val(s["name"]) for s in schools[:4])
                   + (" and more" if len(schools) > 4 else "") + ". Test dates, subjects and how to prepare.")
    jsonld = [
        {"@context": "https://schema.org", "@type": "CollectionPage", "name": title,
         "url": f"{SITE}/schools/{area['slug']}/", "description": description, "inLanguage": "en-GB",
         "hasPart": [{"@type": "WebPage", "name": val(s["name"]), "url": f"{SITE}/schools/{s['slug']}/"}
                     for s in schools]},
        crumb_ld,
    ]
    return page(shell, title=title, description=description, path=f"/schools/{area['slug']}/",
                body="\n\n".join(out), jsonld=jsonld)


def build_index(by_region, shell):
    crumb_html, crumb_ld = crumbs([("Home", "/"), ("Schools", "/schools/")])
    out = [f"    {crumb_html}",
           """    <section class="page-head sch-head">
      <div class="kicker">11+ school guides</div>
      <h1 class="section-title">11+ guides by school</h1>
      <p class="section-sub">For each school: the test it uses, what the test covers, the key dates and how to prepare. Every fact is checked against the school's or council's own pages, and we leave a fact out rather than guess. More schools are being added.</p>
    </section>"""]
    for region, areas in by_region.items():
        blocks = []
        for area, schools in areas:
            blocks.append(f'        <div class="sch-area"><h3><a href="/schools/{area["slug"]}/">{esc(area["name"])}</a></h3>'
                          '<div class="sch-cards">' + "".join(school_card(s) for s in schools) + "</div></div>")
        out.append(f'    <section class="sch-sec">\n      <h2>{esc(region)}</h2>\n' + "\n".join(blocks) + "\n    </section>")
    out.append(cta_block("Practise for the 11+ with Taco",
                         "Short lessons that teach each topic, then exam-style practice and timed mocks in "
                         "maths, English, verbal and non-verbal reasoning. <b>7-day free trial.</b>"))
    title = "11+ school guides: test dates, subjects and places | 11+ Test Coach"
    description = ("11+ exam guides for grammar and selective schools: the test each school uses, "
                   "what it covers, key dates, Year 7 places and how to prepare.")
    jsonld = [{"@context": "https://schema.org", "@type": "CollectionPage", "name": title,
               "url": f"{SITE}/schools/", "description": description, "inLanguage": "en-GB"}, crumb_ld]
    return page(shell, title=title, description=description, path="/schools/",
                body="\n\n".join(out), jsonld=jsonld)


# ---------------------------------------------------------------- sitemap

def sitemap(existing, school_urls):
    """Keep every non-/schools/ entry as it is; replace the /schools/ ones."""
    keep = [m.group(0) for m in re.finditer(r"  <url>.*?</url>", existing, re.S)
            if "/schools/" not in m.group(0)]
    new = [f"  <url>\n    <loc>{SITE}{path}</loc>\n    <lastmod>{lastmod}</lastmod>\n  </url>"
           for path, lastmod in school_urls]
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(keep + new) + "\n</urlset>\n")


# ---------------------------------------------------------------- main

def build(today):
    schools, routes = load()
    shell = read_shell()
    live = [s for s in schools if s.get("publish")]
    live.sort(key=lambda s: val(s["name"]))

    by_area, by_route = defaultdict(list), defaultdict(list)
    for s in live:
        by_area[s["area"]["slug"]].append(s)
        by_route[s["exam_route"]].append(s)
    ctx = {"by_area": by_area, "by_route": by_route}

    files, urls = {}, []
    for s in live:
        text, lastmod = build_school(s, routes[s["exam_route"]], ctx, shell, today)
        files[f"{s['slug']}/index.html"] = text
        urls.append((f"/schools/{s['slug']}/", lastmod))

    areas = {s["area"]["slug"]: s["area"] for s in live}
    region_of = {s["area"]["slug"]: s["region"] for s in live}
    by_region = defaultdict(list)
    for slug, area in sorted(areas.items(), key=lambda kv: kv[1]["name"]):
        by_region[region_of[slug]].append((area, by_area[slug]))
    for slug, area in areas.items():
        siblings = [a for a, _ in by_region[region_of[slug]] if a["slug"] != slug]
        files[f"{slug}/index.html"] = build_area(area, by_area[slug], region_of[slug], siblings,
                                                 routes, shell, today)
        urls.append((f"/schools/{slug}/", max(l for p, l in urls if any(
            p == f"/schools/{x['slug']}/" for x in by_area[slug]))))
    files["index.html"] = build_index(OrderedDict(sorted(by_region.items())), shell)
    urls.insert(0, ("/schools/", max((l for _, l in urls), default=today.isoformat())))

    site_map = sitemap((ROOT / "sitemap.xml").read_text(), urls)
    return files, site_map


def main():
    check = "--check" in sys.argv
    today = dt.date.today()
    if "--today" in sys.argv:
        today = parse_date(sys.argv[sys.argv.index("--today") + 1])
    files, site_map = build(today)

    expected = {OUT / k: v for k, v in files.items()}
    expected[ROOT / "sitemap.xml"] = site_map
    stale_files = [p for p in OUT.rglob("index.html") if p not in expected] if OUT.exists() else []

    if check:
        diff = [p for p, v in expected.items() if not p.exists() or p.read_text() != v] + stale_files
        if diff:
            print("Out of date (run python3 tools/build_schools.py):")
            for p in diff:
                print("  " + str(p.relative_to(ROOT)))
            sys.exit(1)
        print("School pages are up to date.")
        return

    for p in stale_files:
        p.unlink()
        if not any(p.parent.iterdir()):
            p.parent.rmdir()
    for p, v in expected.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(v)
    print(f"Built {len(files)} pages in schools/ and refreshed sitemap.xml.")


if __name__ == "__main__":
    main()
