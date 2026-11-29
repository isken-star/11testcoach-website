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
    /11-plus-tests/<page_slug>/     one page per shared test with a page_slug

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
import unicodedata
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
    "quest": [
        "The papers are multiple choice with a separate answer sheet and are marked by computer, with "
        "each section timed. Practising with an answer sheet and a clock matters as much as knowing the content.",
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


def with_national_dates(route, today):
    """A copy of the route whose latest cycle also has England's council application deadline
    and national offer day (from gov.uk, data/guide_facts.json) where the route doesn't give its
    own. Every grammar school in England is applied for through the home council, so these
    dates hold for each one. Routes outside England (year_group other than Year 7) are unchanged.
    With no dated cycle at all, the cycle is the entry year whose offer day is still ahead."""
    if route.get("year_group", "Year 7") != "Year 7":
        return route
    facts = json.loads((DATA / "guide_facts.json").read_text())["facts"]
    r = json.loads(json.dumps(route))
    cycle, _ = cycles_to_show(r)
    if not cycle:
        year = today.year + (1 if (today.month, today.day) >= (3, 1) else 0)
        cycle = {"entry_year": year, "events": []}
        r["cycles"] = r.get("cycles", []) + [cycle]
    y = cycle["entry_year"]
    have = {e["event"] for e in cycle["events"] if ok(e)}
    offer = dt.date(y, 3, 1)
    while offer.weekday() >= 5:  # "the next working day if it falls on a weekend"
        offer += dt.timedelta(days=1)
    for kind, fact, day in (("caf_deadline", facts["apply_deadline"], f"{y - 1}-10-31"),
                            ("offer_day", facts["offer_day"], offer.isoformat())):
        if kind not in have and ok(fact):
            cycle["events"].append({"event": kind, "value": day, "source": fact["source"],
                                    "checked": fact["checked"], "quote": fact["quote"], "national": True})
    return r


def has_test_dates(route):
    """Whether the route's latest cycle has a sourced date of its own (not just the national ones)."""
    cycle, _ = cycles_to_show(route)
    return bool(cycle) and any(ok(e) and not e.get("national") for e in cycle["events"])


def cycle_note(main, today):
    """A plain warning when the test date isn't known exactly or has passed."""
    tests = [e for e in sorted_events(main) if e["event"] == "test"]
    y = main["entry_year"]
    if all(e.get("national") for e in sorted_events(main)):
        return (f"We haven't found published dates for this test for September {y} entry yet, so check "
                "the official admissions page for registration and the test day. The dates below are "
                "England's council application deadline and offer day, which apply to every grammar school.")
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
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="manifest" href="/site.webmanifest">
<meta name="theme-color" content="#F7FAFF">
<link rel="canonical" href="{url}">
<meta property="og:type" content="article">
<meta property="og:site_name" content="11+ Test Coach">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{SITE}/assets/og-card.jpg">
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


def school_card(s, search=False):
    bits = [b for b in (val(s["town"]),
                        GENDER_LABELS.get(val(s["gender"]) or "", ""),
                        TYPE_LABELS.get(val(s["school_type"]) or "", "")) if b]
    q = ""
    if search:
        words = " ".join(x for x in (val(s["name"]), s.get("short_name"), val(s["town"]),
                                     council_of(s), s["region"], *bits) if x)
        q = f' data-q="{esc(fold(words))}"'
    return (f'<a class="sch-card" href="/schools/{s["slug"]}/"{q}><b>{esc(val(s["name"]))}</b>'
            f'<span>{esc(" · ".join(bits))}</span></a>')


def fold(text):
    """Lower case, no accents or punctuation: what the search box compares."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


# Regions run roughly from London outwards, then Northern Ireland.
REGION_ORDER = ["Greater London", "South East England", "South West England", "East of England",
                "East Midlands", "West Midlands", "North West England", "Yorkshire and the Humber",
                "Northern Ireland"]


def council_of(s):
    """The council a school sits under on the hubs (our grouping, so seeded values count)."""
    return (s.get("local_authority") or {}).get("value") or s["area"]["name"]


def region_slug(region):
    return re.sub(r"[^a-z0-9]+", "-", region.lower()).strip("-")


def council_block(council, schools, hub, search=False):
    head = f'<a href="/schools/{hub}/">{esc(council)}</a>' if hub else esc(council)
    return (f'        <div class="sch-area"><h3>{head} <span class="sch-n">{len(schools)}</span></h3>'
            '<div class="sch-cards">' + "".join(school_card(x, search) for x in schools) + "</div></div>")


# ---------------------------------------------------------------- shared blocks

TESTS_DIR = "11-plus-tests"


def test_path(route):
    return f"/{TESTS_DIR}/{route['page_slug']}/" if route.get("page_slug") else None


def labelled_rows(facts, src):
    """Extra labelled facts ({"label", value, source, checked}) as table rows."""
    rows = []
    for f in facts or []:
        v = src.use(f["label"], f)
        if v:
            rows.append((esc(f["label"]), esc(v) + (f'<small>{esc(f["note"])}</small>' if f.get("note") else "")))
    return rows


def glance(rows, heading, anchor):
    if not rows:
        return None
    dl = "\n".join(f"        <div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in rows)
    return f"""    <section class="sch-sec" id="{anchor}">
      <h2>{heading}</h2>
      <dl class="sch-dl">
{dl}
      </dl>
    </section>"""


def next_exact_test(route, today):
    cycle, _ = cycles_to_show(route)
    if not cycle:
        return None
    future = [e for e in sorted_events(cycle)
              if e["event"] == "test" and is_iso(e["value"]) and parse_date(e["value"]) >= today]
    return future[0] if future else None


def dates_section(route, src, today, heading_prefix="Key dates"):
    cycle, previous = cycles_to_show(route)
    if not cycle:
        return None
    events = sorted_events(cycle)
    for e in events:
        src.use(event_label(e), e)
    note = cycle_note(cycle, today)
    official_next = src.use("Next year's dates", route.get("next_dates_note"))
    if official_next and note:
        note = note.split(" We haven't found")[0] + " " + official_next
    ref = ""
    if previous:
        prev_events = sorted_events(previous)
        for e in prev_events:
            src.use(event_label(e), e)
        ref = (f'\n      <details class="sch-prev">\n        <summary>Last year\'s dates (September '
               f'{previous["entry_year"]} entry), for reference</summary>\n'
               f'        <ol class="sch-dates">\n{date_list(prev_events, today)}\n        </ol>\n      </details>')
    return f"""    <section class="sch-sec" id="dates">
      <h2>{heading_prefix} for September {cycle['entry_year']} entry</h2>
      {f'<p class="sch-note">{esc(note)}</p>' if note else ''}
      <ol class="sch-dates">
{date_list(events, today)}
      </ol>{ref}
      <p class="sch-small">Dates can change. Always confirm them on the official page before you plan around them.</p>
    </section>"""


def date_faqs(route, label, today):
    """FAQ answers about test and registration dates, for a test or a school."""
    cycle, previous = cycles_to_show(route)
    faq = []
    if not cycle:
        return faq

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
        faq.append((f"When is {label}?", " ".join(answers) + " Check the official page for any change."))
    regs = [e for e in sorted_events(cycle) if e["event"] in ("registration_opens", "registration_closes")]
    if regs:
        faq.append((f"When is registration for {label}?",
                    f"For September {cycle['entry_year']} entry: "
                    + " ".join(f"{event_label(e)}: {event_when(e, short=True)}." for e in regs)))
    return faq


def app_box(route, short=False):
    app_match = [x for x in route.get("app_match", []) if x in APP_SUBJECTS]
    if not app_match:
        return ""
    lines = [APP_SUBJECT_COPY[x] for x in app_match]
    if short:
        lines = [subject_list(SUBJECT_LABELS[x] for x in app_match)[:1].upper()
                 + subject_list(SUBJECT_LABELS[x] for x in app_match)[1:]
                 + ": short lessons that teach each topic, then exam-style practice"]
    html_ = ("      <div class=\"sch-app\">\n        <h3>Where 11+ Test Coach helps</h3>\n        <ul>"
             + "".join(f"<li>{esc(l)}.</li>" for l in lines)
             + "<li>Timed mock tests, and Taco's hints that point at the method without giving away the answer.</li>"
             + "</ul>\n")
    if route.get("not_covered"):
        html_ += (f"        <p>The app doesn't cover {esc(route['not_covered'])}, so plan "
                  "separate practice for that part of the test.</p>\n")
    return html_ + "      </div>"


# Free sample papers written in a test's style (tools/build_samples.py).
SAMPLE_PAPER = {
    "kent-test": ("kent-test-style", "Kent Test-style practice paper"),
    "buckinghamshire-secondary-transfer-test": ("bucks-style", "Bucks-style sample paper"),
    "seag-entrance-assessment": ("seag-style", "SEAG-style practice paper"),
}


def paper_line(route):
    paper = SAMPLE_PAPER.get(route["id"]) or (("gl-style", "GL-style sample paper") if val(route["exam_type"]) == "gl" else None)
    if not paper:
        return ""
    return (f'<p>Try our free <a href="/11-plus-sample-papers/{paper[0]}/">{paper[1]}</a>: our own questions in the style '
            "of this test, marked on screen with an explanation for every answer.</p>")


def prepare_section(route, src):
    exam_type = val(route["exam_type"])
    familiar = src.use("Familiarisation materials", route["familiarisation_url"])
    prep = [esc(x) for x in PREP_COPY.get(exam_type, [])]
    if familiar:
        prep.append(f'The official familiarisation materials are <a href="{esc(familiar)}" rel="noopener">here</a>. '
                    "Go through them with your child so the format holds no surprises.")
    paper = SAMPLE_PAPER.get(route["id"])
    if paper:
        prep.append(f'Try our free <a href="/11-plus-sample-papers/{paper[0]}/">{paper[1]}</a>: our own questions in the style '
                    "of this test, marked on screen with an explanation for every answer, or printed with the answers.")
    elif exam_type == "gl":
        prep.append('Try our free <a href="/11-plus-sample-papers/gl-style/">GL-style sample paper</a>: our own questions in '
                    "GL Assessment's multiple-choice style, marked on screen with an explanation for every answer.")
    else:
        prep.append('For general practice in the four 11+ subjects, try our free <a href="/11-plus-sample-papers/">sample papers</a>. '
                    "This school's own test may look different, so use them for the skills rather than the format.")
    paras = "\n".join(f"      <p>{x}</p>" for x in prep)
    general = "".join(f"<li>{esc(x)}</li>" for x in PREP_GENERAL)
    return f"""    <section class="sch-sec" id="prepare">
      <h2>How to prepare</h2>
{paras}
      <ul class="sch-list">{general}</ul>
{app_box(route)}
    </section>"""


def mid_cta(route, today, who):
    """A compact download prompt right after the dates, with a live countdown when
    an exact test date is ahead. The countdown is filled in by the browser, so a
    static page never shows a stale number."""
    nxt = next_exact_test(route, today)
    countdown = (f'<b class="sch-countdown" data-test-date="{nxt["value"]}" hidden></b> ' if nxt else "")
    return f"""    <aside class="sch-midcta">
      <p>{countdown}Practise for {esc(who)} with short lessons, exam-style questions and timed mocks. <b>Try it free for 7 days.</b></p>
      <a class="store-badge" href="{esc(APP_STORE)}"><img src="/assets/app-store-badge.svg" alt="Download on the App Store" width="135" height="45"></a>
    </aside>"""


COUNTDOWN_JS = """<script>
  (function () {
    document.querySelectorAll('[data-test-date]').forEach(function (el) {
      var days = Math.ceil((new Date(el.dataset.testDate + 'T09:00:00') - new Date()) / 86400000);
      if (days < 1) return;
      el.textContent = days < 14 ? days + ' days to test day.' : Math.floor(days / 7) + ' weeks to test day.';
      el.hidden = false;
    });
  })();
</script>"""


def faq_section(faq, heading="Questions parents ask"):
    if not faq:
        return None
    items = "\n".join(f"        <details>\n          <summary>{esc(q)}</summary>\n          <p>{esc(a)}</p>\n        </details>"
                      for q, a in faq)
    return f"""    <section class="sch-sec" id="faq">
      <h2>{heading}</h2>
      <div class="faq">
{items}
      </div>
    </section>"""


def faq_ld(faq):
    return {"@context": "https://schema.org", "@type": "FAQPage",
            "mainEntity": [{"@type": "Question", "name": q,
                            "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}


def sources_section(src, subject_line):
    srcs = "\n".join(
        f'        <li><a href="{esc(u)}" rel="noopener nofollow">{esc(short_url(u))}</a>: {esc(", ".join(e["labels"]))}'
        f' <span>(checked {fmt_short(e["checked"])})</span></li>'
        for u, e in src.items.items())
    return f"""    <section class="sch-sec sch-sources">
      <h2>Sources</h2>
      <ol>
{srcs}
      </ol>
      <p class="sch-small">11+ Test Coach is an independent practice app. We are not connected to {esc(subject_line)}. We only show facts we have checked against an official source. If something has changed, please tell us at <a href="mailto:help@11testcoach.co.uk">help@11testcoach.co.uk</a>.</p>
    </section>"""


def stats_section(stats, src):
    """Admissions statistics as a table: one row per measure, one column per entry year."""
    shown = [f for f in stats or [] if ok(f)]
    if not shown:
        return None
    for f in shown:
        src.use("Admissions figures", f)
    years = sorted({f["entry_year"] for f in shown}, reverse=True)[:3]
    cell = {(f["label"], f["entry_year"]): f for f in shown}
    # Measures with long text (e.g. Kent's description of how the last place
    # went) don't fit a table cell on a phone: list them by year instead.
    long_labels = list(OrderedDict.fromkeys(f["label"] for f in shown if len(str(f["value"])) > 28))
    labels = [l for l in OrderedDict.fromkeys(f["label"] for f in shown) if l not in long_labels]
    long_html = ""
    for l in long_labels:
        items = "".join(f'<div><dt>{y}</dt><dd>{esc(cell[(l, y)]["value"])}</dd></div>'
                        for y in years if (l, y) in cell)
        long_html += f'\n      <h3>{esc(l)}</h3>\n      <dl class="sch-dl sch-dl-years">{items}</dl>'
    head = "".join(f'<th scope="col">{y}</th>' for y in years)
    body = "\n".join(
        f'          <tr><th scope="row">{esc(l)}</th>'
        + "".join(f'<td>{esc(cell[(l, y)]["value"]) if (l, y) in cell else "–"}</td>' for y in years)
        + "</tr>" for l in labels)
    notes = [f'{f["label"]} ({f["entry_year"]}): {f["note"]}' for f in shown if f.get("note")]
    notes_html = "".join(f'\n      <p class="sch-small">{esc(n)}</p>' for n in notes)
    return f"""    <section class="sch-sec" id="stats">
      <h2>How competitive is it?</h2>
      <p>Published admissions figures, by year of entry in September.</p>
      <div class="sch-table-wrap">
        <table class="sch-table">
          <thead><tr><th scope="col"><span class="sch-vh">Measure</span></th>{head}</tr></thead>
          <tbody>
{body}
          </tbody>
        </table>
      </div>{long_html}{notes_html}
    </section>"""


def events_section(events, src, today):
    shown = sorted((e for e in events or [] if ok(e)), key=event_date)
    # Keep upcoming events and anything in the last four months.
    shown = [e for e in shown if (today - event_date(e)).days <= 120]
    if not shown:
        return None
    for e in shown:
        src.use(event_label(e), e)
    return f"""    <section class="sch-sec" id="open-days">
      <h2>Open days and events</h2>
      <ol class="sch-dates">
{date_list(shown, today)}
      </ol>
      <p class="sch-small">Some events need booking. Check the school's website for times and places.</p>
    </section>"""


def publish_problems(s):
    """What a school still needs before its page is worth publishing."""
    need = []
    for key in ("name", "official_admissions_url", "year7_places", "eligibility"):
        if not ok(s.get(key)):
            need.append(key)
    today = TODAY[0]
    recent = [e for e in s.get("open_events", []) if ok(e) and (today - event_date(e)).days <= 120]
    # A bare admission number says nothing about competition: it doesn't count.
    real = [f for f in s.get("stats", []) if ok(f)
            and not re.match(r"(places|pan|admission number|published admission)", f.get("label", ""), re.I)]
    if not real and not recent:
        need.append("at least one admissions statistic or open event")
    return need


# ---------------------------------------------------------------- school page

def build_school(s, route, ctx, shell, today):
    route = with_national_dates(route, today)
    src = Sources()
    name = src.use("School name", s["name"])
    town = src.use("Town", s["town"])
    area_label = route.get("area_label", "Local authority")
    council = src.use(area_label, s["local_authority"])
    gender = src.use("Admits", s["gender"])
    stype = src.use("School type", s["school_type"])
    # Northern Ireland calls the first year of secondary school Year 8.
    yg = route.get("year_group", "Year 7")
    places = src.use(f"{yg} places", s["year7_places"])
    eligibility = src.use("Who can apply", s["eligibility"])
    admissions = src.use("Official admissions page", s["official_admissions_url"])
    # The school's own description of its test wins over the shared route name.
    route_test = src.use("Test name", route["name"]) if not ok(s.get("test_name")) else val(route["name"]) if ok(route["name"]) else None
    test_name = route_test
    if ok(s.get("test_name")) and not test_path(route):
        test_name = re.sub(r"^the\s+", "", src.use("Test name", s["test_name"]), flags=re.I)
    elif ok(s.get("test_name")):
        test_name = src.use("Test name", route["name"])
    # A school's own published pass mark wins. A route-wide one is shown only
    # where it applies (e.g. West Midlands' 205 is for the Birmingham schools).
    scope = route.get("qualifying_applies_to")
    if ok(s.get("qualifying_score")):
        qualifying = src.use("Qualifying score", s["qualifying_score"])
    elif not scope or val(s["local_authority"]) in scope:
        qualifying = src.use("Qualifying score", route["qualifying_score"])
    else:
        qualifying = None
    tpath = test_path(route)
    who = possessive(s.get("short_name") or name) + " test"

    area = s["area"]
    trail = [("Home", "/"), ("Schools", "/schools/"),
             (area["name"], f"/schools/{area['slug']}/"), (name, f"/schools/{s['slug']}/")]
    crumb_html, crumb_ld = crumbs(trail)
    faq, out = [], [f"    {crumb_html}"]

    # ---- head
    facts_line = " · ".join(b for b in (
        town, GENDER_LABELS.get(gender or ""), TYPE_LABELS.get(stype or "", stype)) if b)
    test_ref = (f'<a href="{tpath}"><b>{esc(test_name)}</b></a>' if tpath else f"<b>{esc(test_name)}</b>")
    aka = route.get("aka")
    intro = [f"{esc(name)} selects pupils with an 11+ test" + (f" ({esc(aka)})" if aka else "")
             + (f": the {test_ref}" if test_name else "") + "."]
    if places:
        intro.append(f"{yg.replace(' ', '&nbsp;')} places: {esc(places)}.")
    out.append(f"""    <section class="page-head sch-head">
      <div class="kicker">11+ school guide</div>
      <h1 class="section-title">{esc(name)} 11+ exam</h1>
      {f'<p class="sch-facts">{esc(facts_line)}</p>' if facts_line else ''}
      <p class="section-sub">{' '.join(intro)}</p>
      <p class="sch-checked">Last checked {{LAST_CHECKED}} against the official sources listed at the bottom of this page.</p>
    </section>""")

    # ---- the school at a glance
    rows = []
    if places:
        note = s["year7_places"].get("note")
        rows.append((f"{yg} places", esc(places) + (f'<small>{esc(note)}</small>' if note else "")))
    if test_name:
        rows.append(("Entrance test", (f'<a href="{tpath}">{esc(test_name)}</a>' if tpath else esc(test_name))))
    if qualifying:
        rows.append(("Test pass standard" if tpath else "Qualifying score", esc(qualifying)))
    rows += labelled_rows(s.get("extra"), src)
    if council:
        rows.append((area_label, esc(council)))
    out.append(glance(rows, "The school at a glance", "school"))

    # ---- competitiveness, open days, who can apply
    for block in (stats_section(s.get("stats"), src), events_section(s.get("open_events"), src, today)):
        if block:
            out.append(block)
    if eligibility:
        out.append(f"""    <section class="sch-sec" id="eligibility">
      <h2>Who gets a place</h2>
      <p>{esc(eligibility)}</p>
    </section>""")

    if tpath:
        # The test has its own page: show only the essentials here and link to it,
        # so dozens of schools sharing a test don't repeat the same long text.
        cycle, _ = cycles_to_show(route)
        nxt = sorted_events(cycle) if cycle else []
        for e in nxt:
            src.use(event_label(e), e)
        key_events = route.get("key_events", ("registration_opens", "registration_closes", "test", "results",
                                              "caf_deadline", "offer_day"))
        key = [e for e in nxt if e["event"] in key_events]
        note = cycle_note(cycle, today) if cycle else None
        official_next = src.use("Next year's dates", route.get("next_dates_note"))
        if official_next and note:
            note = note.split(" We haven't found")[0] + " " + official_next
        out.append(f"""    <section class="sch-sec" id="test">
      <h2>The {esc(test_name)}</h2>
      <p>{esc(name)} doesn't set its own 11+ paper. Children sit the {esc(test_name)}{f", which covers {esc(subject_list(in_sentence(x) for x in val(route['subjects'])))}" if ok(route['subjects']) else ''}.</p>
      {f'<p><b>Format:</b> {esc(src.use("Test format", route["format"]))}</p>' if ok(route.get("format")) else ''}
      {f'<p class="sch-note">{esc(note)}</p>' if note else ''}
      {f'<h3>Timeline for September {cycle["entry_year"]} entry</h3>' if key else ''}
      {f'<ol class="sch-dates">{chr(10)}{date_list(key, today)}{chr(10)}      </ol>' if key else ''}
      <p><a class="btn ghost" href="{tpath}">Full {esc(test_name)} guide: format, all dates and how to prepare</a></p>
    </section>""")
        out.append(mid_cta(route, today, who))
        out.append(f"""    <section class="sch-sec" id="prepare">
      <h2>Getting ready</h2>
      <p>{esc(' '.join(PREP_COPY.get(val(route['exam_type']), [])[:1]))}</p>
      {paper_line(route)}
{app_box(route, short=True)}
    </section>""")
        faq += [x for x in date_faqs(route, f"the 11+ test for {name}", today) if x[0].startswith("When is the")]
    else:
        # The school's own test: the full test guide lives on this page.
        fmt = src.use("Test format", route["format"])
        provider = src.use("Test provider", route["provider"])
        subjects = src.use("Subjects tested", route["subjects"]) or []
        trows = [(k, esc(v)) for k, v in (("Written by", provider), ("Covers", subject_list(subjects)),
                                          ("Format", fmt)) if v]
        trows += labelled_rows(route.get("glance"), src)
        out.append(glance(trows, "The test at a glance", "exam"))
        d = dates_section(route, src, today, "Timeline")
        if d:
            out.append(d)
        out.append(mid_cta(route, today, who))
        out.append(prepare_section(route, src))
        faq += date_faqs(route, f"the 11+ test for {name}", today)
        if subjects:
            faq.append((f"What is in the 11+ test for {name}?",
                        f"{subject_list(subjects)}." + (f" {fmt}" if fmt else "")))

    # ---- school FAQ
    if places:
        faq.append((f"How many {yg} places does {name} have?",
                    f"{places[:1].upper() + places[1:]}." + (f" {s['year7_places']['note']}" if s['year7_places'].get('note') else "")))
    if qualifying:
        faq.append((f"What score does my child need for {name}?", qualifying
                    if not qualifying[:1].isdigit() else f"The qualifying score is {qualifying}."))
    if eligibility:
        faq.append((f"How are places at {name} given out?", eligibility))
    stats = [f for f in s.get("stats", []) if ok(f)]
    if stats:
        latest = max(f["entry_year"] for f in stats)
        faq.append((f"How hard is it to get into {name}?",
                    f"For September {latest} entry: " + " ".join(
                        f"{f['label']}: {f['value']}." for f in stats if f["entry_year"] == latest)))
    out.append(faq_section(faq))

    out.append(f"""    <section class="sch-sec sch-official">
      <h2>Official admissions information</h2>
      <p>The school's own admissions page has the full policy, the forms and any changes to dates.</p>
      <a class="btn ghost" href="{esc(admissions)}" rel="noopener">{esc(name)} admissions ({esc(domain(admissions))})</a>
    </section>""")
    app_names = subject_list(SUBJECT_LABELS[x] for x in route.get("app_match", []) if x in APP_SUBJECTS)
    out.append(cta_block(f"Practise for {who}",
                         "Short lessons that teach each topic, then exam-style practice and timed mocks"
                         + (f" in {esc(app_names)}" if app_names else "") + ". <b>7-day free trial.</b>"))

    # ---- related
    same_area = [x for x in ctx["by_area"][area["slug"]] if x["slug"] != s["slug"]]
    same_route = [x for x in ctx["by_route"][s["exam_route"]]
                  if x["slug"] != s["slug"] and x["area"]["slug"] != area["slug"]]
    rel = []
    if same_area:
        rel.append(f'      <h3>Other schools in {esc(area["name"])}</h3>\n      <div class="sch-cards">'
                   + "".join(school_card(x) for x in same_area) + "</div>")
    if route.get("not_shared"):
        same_route = []
    if same_route:
        rel.append(f'      <h3>Other schools that use {"the " + esc(route_test) if route_test else "the same test"}</h3>\n      <div class="sch-cards">'
                   + "".join(school_card(x) for x in same_route) + "</div>")
    links = [f'<a href="/schools/{area["slug"]}/">All 11+ schools in {esc(area["name"])}</a>']
    if tpath:
        links.append(f'<a href="{tpath}">{esc(test_name)} guide</a>')
    links.append('<a href="/schools/">All schools</a>')
    rel.append(f'      <p class="sch-small">{" · ".join(links)}</p>')
    out.append('    <section class="sch-sec" id="related">\n      <h2>Related</h2>\n' + "\n".join(rel) + "\n    </section>")

    out.append(sources_section(src, f"{name}, the test provider or {route.get('authority', 'the local council')}"))

    # ---- meta
    # Promise only what the page shows: "test dates" only when there is a dates list.
    has_dates = has_test_dates(route) and any('class="sch-dates"' in (x or "") for x in out)
    if has_dates and stats:
        options = (f"{name} 11+: places, test dates and admissions figures", f"{name} 11+: places and test dates")
    elif has_dates:
        options = (f"{name} 11+: places, test dates and who gets in", f"{name} 11+: places and test dates")
    elif stats:
        options = (f"{name} 11+: places, admissions figures and who gets in", f"{name} 11+: places and admissions figures")
    else:
        options = (f"{name} 11+: places and who gets in",)
    title = next((c + " | 11+ Test Coach" for c in options if len(c) <= 52),
                 next((c for c in options + (f"{name} 11+ guide",) if len(c) <= 65), f"{name} 11+"))
    # The school's own numbers lead the description, so no two read alike.
    lead = []
    apps = None
    if stats:
        latest = max(f["entry_year"] for f in stats)
        apps = next((f for f in stats if f["entry_year"] == latest and re.match(r"applications", f["label"], re.I)), None)
    if places and places.isdigit() and apps and re.fullmatch(r"[\d,]+", str(apps["value"])):
        lead.append(f"{apps['value']} applications for {places} {yg} places (September {apps['entry_year']} entry)")
    elif places and places.isdigit():
        lead.append(f"{places} {yg} places")
    if test_name:
        lead.append(f"the {test_name}")
    lead.append("who gets a place")
    if has_dates:
        lead.append("key dates")
    description = f"{name} 11+ guide: " + ", ".join(lead[:-1]) + (" and " if len(lead) > 1 else "") + lead[-1] + "."
    while len(description) > 158 and len(lead) > 1:
        lead.pop(1 if len(lead) > 2 else 0)
        description = f"{name} 11+ guide: " + ", ".join(lead[:-1]) + (" and " if len(lead) > 1 else "") + lead[-1] + "."

    school_ld = {"@type": "School", "name": name, "url": admissions,
                 "address": {"@type": "PostalAddress", "addressCountry": "GB",
                             **({"addressLocality": town} if town else {}),
                             **({"addressRegion": council} if council else {})}}
    body = "\n\n".join(x for x in out if x).replace("{LAST_CHECKED}", fmt_short(src.latest()))
    jsonld = [
        {"@context": "https://schema.org", "@type": "WebPage", "name": title,
         "url": f"{SITE}/schools/{s['slug']}/", "description": description,
         "dateModified": src.latest(), "inLanguage": "en-GB",
         "isPartOf": {"@type": "WebSite", "name": "11+ Test Coach", "url": SITE + "/"},
         "about": school_ld},
        crumb_ld, faq_ld(faq)]
    text = page(shell, title=title, description=description, path=f"/schools/{s['slug']}/",
                body=body + "\n" + COUNTDOWN_JS, jsonld=jsonld)
    # Each school gets its own App Store campaign token (max 40 characters), so App Store
    # Connect shows which school pages lead to downloads.
    ct = ("sch-" + s["slug"].removesuffix("-11-plus"))[:40].rstrip("-")
    return text.replace(esc(APP_STORE), esc(APP_STORE.replace("ct=web-schools", f"ct={ct}"))), src.latest()


# ---------------------------------------------------------------- test page

def build_test(route, schools_live, all_schools, shell, today):
    src = Sources()
    name = src.use("Test name", route["name"])
    provider = src.use("Test provider", route["provider"])
    fmt = src.use("Test format", route["format"])
    subjects = src.use("Subjects tested", route["subjects"]) or []
    qualifying = src.use("Pass standard", route["qualifying_score"])
    official = src.use("Official test page", route["official_url"])
    path = test_path(route)
    trail = [("Home", "/"), ("11+ tests", f"/{TESTS_DIR}/"), (name, path)]
    crumb_html, crumb_ld = crumbs(trail)
    out = [f"    {crumb_html}"]

    cycle, _ = cycles_to_show(route)
    nxt = next_exact_test(route, today)
    count_list = src.use("Schools that use the test", route.get("schools_list"))
    # A test with no pass mark (e.g. SEAG: schools rank by score) says "results" instead.
    std = "pass mark" if qualifying else "results"
    intro = [f"Everything parents need about the {esc(name)}: what's in it, the key dates, "
             + ("the pass standard" if qualifying else "how results are used") + " and how to prepare."]
    if count_list:
        intro.append(f"It is used by {len(count_list)} schools.")
    out.append(f"""    <section class="page-head sch-head">
      <div class="kicker">11+ test guide</div>
      <h1 class="section-title">The {esc(name)}: dates, format and {std}</h1>
      <p class="section-sub">{' '.join(intro)}</p>
      <p class="sch-checked">Last checked {{LAST_CHECKED}} against the official sources listed at the bottom of this page.</p>
    </section>""")

    rows = [(k, esc(v)) for k, v in (("Run by", provider), ("Covers", subject_list(subjects)),
                                     ("Format", fmt), ("Pass standard", qualifying)) if v]
    rows += labelled_rows(route.get("glance"), src)
    out.append(glance(rows, "The test at a glance", "exam"))
    d = dates_section(route, src, today)
    if d:
        out.append(d)
    out.append(mid_cta(route, today, f"the {name}"))

    if subjects:
        lis = "".join(f"<li>{esc(x)}</li>" for x in subjects)
        out.append(f"""    <section class="sch-sec" id="covers">
      <h2>What the test covers</h2>
      <ul class="sch-chips">{lis}</ul>
    </section>""")

    # Pass standard and results over the years.
    history = [f for f in route.get("pass_history", []) if ok(f)]
    numbers = [f for f in route.get("numbers", []) if ok(f)]
    if history or numbers:
        tbl = stats_section(history + numbers, src)
        out.append(tbl.replace("How competitive is it?", "Pass standard and results by year")
                      .replace("Published admissions figures, by year of entry in September.",
                               "Published figures, by year of entry in September."))

    out.append(prepare_section(route, src))

    # Schools.
    live_by_name = {val(s["name"]): s for s in schools_live}
    if count_list:
        items = []
        for sc in count_list:
            s = (next((x for x in schools_live if x["slug"] == sc.get("slug")), None)
                 or live_by_name.get(sc["name"]))
            label = esc(sc["name"]) + (f' <span>{esc(sc["town"])}</span>' if sc.get("town") else "")
            items.append(f'<li><a href="/schools/{s["slug"]}/">{label}</a></li>' if s else f"<li>{label}</li>")
        out.append(f"""    <section class="sch-sec" id="schools">
      <h2>Schools that use the {esc(name)}</h2>
      <p>Schools with a link have a full guide: places, admissions figures and who gets a place.</p>
      <ul class="sch-schools">{''.join(items)}</ul>
    </section>""")
    elif schools_live:
        out.append(f'    <section class="sch-sec" id="schools">\n      <h2>Schools that use the {esc(name)}</h2>\n      <div class="sch-cards">'
                   + "".join(school_card(s) for s in schools_live) + "</div>\n    </section>")

    faq = date_faqs(route, f"the {name}", today)
    if subjects:
        faq.append((f"What is in the {name}?", f"{subject_list(subjects)}." + (f" {fmt}" if fmt else "")))
    if qualifying:
        faq.append((f"What is the pass mark for the {name}?", qualifying))
    for f in route.get("faq_extra", []):
        if ok(f):
            src.use(f["question"], f)
            faq.append((f["question"], f["value"]))
    faq.append((f"How can my child prepare for the {name}?",
                " ".join(PREP_COPY.get(val(route["exam_type"]), [])[:1])
                + " Short, regular practice works best: find the weak topics early, teach them, then practise "
                "and finish with timed mock tests. 11+ Test Coach has lessons, practice and mock tests, "
                "with a 7-day free trial."))
    out.append(faq_section(faq))
    if official:
        out.append(f"""    <section class="sch-sec sch-official">
      <h2>Official information</h2>
      <p>The official page has registration, the familiarisation materials and any change to dates.</p>
      <a class="btn ghost" href="{esc(official)}" rel="noopener">{esc(name)} ({esc(domain(official))})</a>
    </section>""")
    out.append(cta_block(f"Practise for the {name}",
                         "Short lessons that teach each topic, then exam-style practice and timed mocks. "
                         "<b>7-day free trial.</b>"))
    out.append(sources_section(src, f"the {name}, its schools or {route.get('authority', 'the local council')}"))

    year = ""
    title = next(c for c in (f"{name}{year}: dates, format and {std} | 11+ Test Coach",
                             f"{name}{year}: dates, format and {std}", f"{name}{year} guide")
                 if len(c) <= 65 or c.endswith(" guide"))
    description = (f"The {name}{year}: registration and test dates, what the papers cover, " + ("the pass standard" if qualifying else "how results are used") + " "
                   "and how to prepare, checked against official sources.")
    body = "\n\n".join(x for x in out if x).replace("{LAST_CHECKED}", fmt_short(src.latest()))
    jsonld = [
        {"@context": "https://schema.org", "@type": "WebPage", "name": title, "url": SITE + path,
         "description": description, "dateModified": src.latest(), "inLanguage": "en-GB",
         "isPartOf": {"@type": "WebSite", "name": "11+ Test Coach", "url": SITE + "/"},
         "about": {"@type": "Thing", "name": name, **({"url": official} if official else {})}},
        crumb_ld, faq_ld(faq)]
    return page(shell, title=title, description=description, path=path,
                body=body + "\n" + COUNTDOWN_JS, jsonld=jsonld), src.latest()


def build_tests_index(test_routes, shell):
    crumb_html, crumb_ld = crumbs([("Home", "/"), ("11+ tests", f"/{TESTS_DIR}/")])
    cards = "".join(f'<a class="sch-card" href="{test_path(r)}"><b>{esc(val(r["name"]))}</b>'
                    f'<span>{esc(subject_list(val(r["subjects"]) or []))}</span></a>' for r in test_routes)
    out = [f"    {crumb_html}",
           """    <section class="page-head sch-head">
      <div class="kicker">11+ test guides</div>
      <h1 class="section-title">11+ tests explained</h1>
      <p class="section-sub">Many grammar schools share one 11+ test. Each guide covers the format, the dates, the pass standard and how to prepare, checked against official sources. New to the 11+? Start with <a href="/what-is-the-11-plus/">what the 11+ is and how it works</a>.</p>
    </section>""",
           f'    <section class="sch-sec">\n      <div class="sch-cards">{cards}</div>\n'
           '      <p class="sch-small"><a href="/schools/">Find your school</a></p>\n    </section>',
           '    <section class="sch-sec">\n      <h2>Free sample papers</h2>\n'
           '      <p>Practise in the style of the main tests with our free papers: sit them on screen with instant marking, '
           'or print them with the answers. <a href="/11-plus-sample-papers/">See all free sample papers</a>.</p>\n    </section>',
           cta_block("Practise for the 11+ with Taco",
                     "Short lessons that teach each topic, then exam-style practice and timed mocks in "
                     "maths, English, verbal and non-verbal reasoning. <b>7-day free trial.</b>")]
    title = "11+ tests explained: dates, format and pass marks | 11+ Test Coach"
    description = "Guides to the 11+ tests shared by grammar schools: format, registration and test dates, pass standard and how to prepare."
    jsonld = [{"@context": "https://schema.org", "@type": "CollectionPage", "name": title,
               "url": f"{SITE}/{TESTS_DIR}/", "description": description, "inLanguage": "en-GB"}, crumb_ld]
    return page(shell, title=title, description=description, path=f"/{TESTS_DIR}/",
                body="\n\n".join(out), jsonld=jsonld)


# ---------------------------------------------------------------- hubs

def build_area(area, schools, region, siblings, routes, shell, today):
    trail = [("Home", "/"), ("Schools", "/schools/"), (area["name"], f"/schools/{area['slug']}/")]
    crumb_html, crumb_ld = crumbs(trail)
    route_ids = {s["exam_route"] for s in schools}
    out = [f"    {crumb_html}",
           f"""    <section class="page-head sch-head">
      <div class="kicker">11+ schools</div>
      <h1 class="section-title">11+ schools in {esc(area['name'])}</h1>
      <p class="section-sub">Guides to the grammar and selective schools in {esc(area['name'])}: places, admissions figures, who gets a place, and the test each one uses.</p>
    </section>"""]
    out.append('    <section class="sch-sec">\n      <h2>Schools</h2>\n      <div class="sch-cards">'
               + "".join(school_card(s) for s in schools) + "</div>\n    </section>")
    tests = [routes[r] for r in sorted(route_ids) if test_path(routes[r])]
    if tests:
        out.append('    <section class="sch-sec">\n      <h2>The tests</h2>\n      <div class="sch-cards">'
                   + "".join(f'<a class="sch-card" href="{test_path(r)}"><b>{esc(val(r["name"]))}</b>'
                             f'<span>Format, dates, {"pass standard" if ok(r["qualifying_score"]) else "results"} and how to prepare</span></a>' for r in tests)
                   + "</div>\n    </section>")
    out.append(f'    <section class="sch-sec">\n      <h2>Also in {esc(region)}</h2>\n      <p class="sch-links">'
               + " · ".join([f'<a href="/schools/{region_slug(region)}/">All schools in {esc(region)}</a>']
                            + [f'<a href="/schools/{a["slug"]}/">{esc(a["name"])}</a>' for a in siblings])
               + "</p>\n    </section>")
    out.append(cta_block("Practise for the 11+ with Taco",
                         "Short lessons that teach each topic, then exam-style practice and timed mocks in "
                         "maths, English, verbal and non-verbal reasoning. <b>7-day free trial.</b>"))
    title = f"11+ schools in {area['name']}: places, dates and tests | 11+ Test Coach"
    description = (f"11+ guides for grammar and selective schools in {area['name']}: "
                   + ", ".join(val(s["name"]) for s in schools[:4])
                   + (" and more" if len(schools) > 4 else "") + ". Places, admissions figures and test dates.")
    jsonld = [
        {"@context": "https://schema.org", "@type": "CollectionPage", "name": title,
         "url": f"{SITE}/schools/{area['slug']}/", "description": description, "inLanguage": "en-GB",
         "hasPart": [{"@type": "WebPage", "name": val(s["name"]), "url": f"{SITE}/schools/{s['slug']}/"}
                     for s in schools]},
        crumb_ld]
    return page(shell, title=title, description=description, path=f"/schools/{area['slug']}/",
                body="\n\n".join(out), jsonld=jsonld)


SEARCH_JS = """<script>
  (function () {
    var box = document.getElementById('sch-q'), count = document.getElementById('sch-count'),
        none = document.getElementById('sch-none'), cards = document.querySelectorAll('[data-q]'),
        total = cards.length;
    function fold(t) { return t.normalize('NFKD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim(); }
    function run() {
      var words = fold(box.value).split(' ').filter(Boolean), shown = 0;
      cards.forEach(function (c) {
        var hit = words.every(function (w) { return c.dataset.q.indexOf(w) > -1; });
        c.hidden = !hit; if (hit) shown++;
      });
      document.querySelectorAll('.sch-area, .sch-region').forEach(function (g) {
        g.hidden = !g.querySelector('[data-q]:not([hidden])');
      });
      count.textContent = words.length ? shown + (shown === 1 ? ' school matches' : ' schools match') : total + ' schools';
      none.hidden = shown > 0;
    }
    box.addEventListener('input', run);
    // The homepage search sends ?q=...: start with it filled in.
    var q = new URLSearchParams(location.search).get('q');
    if (q) box.value = q.slice(0, 80);
    run();
  })();
</script>"""


def build_index(regions, hubs, test_routes, shell):
    """regions: {region: {council: [schools]}}; hubs: council -> hub slug (councils with their own page)."""
    crumb_html, crumb_ld = crumbs([("Home", "/"), ("Schools", "/schools/")])
    total = sum(len(x) for r in regions.values() for x in r.values())
    nav = "".join(f'<a href="#{region_slug(r)}">{esc(r)} <small>{sum(len(x) for x in c.values())}</small></a>'
                  for r, c in regions.items())
    out = [f"    {crumb_html}",
           f"""    <section class="page-head sch-head">
      <div class="kicker">11+ school guides</div>
      <h1 class="section-title">Find your 11+ school</h1>
      <p class="section-sub">Guides to {total} grammar and selective schools: Year 7 places, recent admissions figures, who gets a place, and the test each one uses. Every fact is checked against the school's or council's own pages.</p>
      <div class="sch-find" role="search">
        <label for="sch-q">Search by school, town or council</label>
        <input id="sch-q" type="search" placeholder="e.g. Torbay, Reading or Tiffin" autocomplete="off" spellcheck="false">
        <p id="sch-count" aria-live="polite"></p>
      </div>
      <nav class="sch-regions" aria-label="Jump to a region">{nav}</nav>
    </section>""",
           '    <p class="sch-none" id="sch-none" hidden>No school matches that. Try a town or council name, or pick a region above.</p>']
    for region, councils in regions.items():
        n = sum(len(x) for x in councils.values())
        out.append(f'    <section class="sch-sec sch-region" id="{region_slug(region)}">\n'
                   f'      <h2><a href="/schools/{region_slug(region)}/">{esc(region)}</a> <span class="sch-n">{n} schools</span></h2>\n'
                   + "\n".join(council_block(c, xs, hubs.get(c), True) for c, xs in councils.items())
                   + "\n    </section>")
    if test_routes:
        out.append('    <section class="sch-sec">\n      <h2>Guides to the tests</h2>\n      <div class="sch-cards">'
                   + "".join(f'<a class="sch-card" href="{test_path(r)}"><b>{esc(val(r["name"]))}</b>'
                             f'<span>Format, dates and {"pass standard" if ok(r["qualifying_score"]) else "results"}</span></a>' for r in test_routes)
                   + "</div>\n    </section>")
    out.append(cta_block("Practise for the 11+ with Taco",
                         "Short lessons that teach each topic, then exam-style practice and timed mocks in "
                         "maths, English, verbal and non-verbal reasoning. <b>7-day free trial.</b>"))
    title = "Find your 11+ school: grammar school guides by region | 11+ Test Coach"
    description = (f"Search {total} grammar and selective schools by name, town or council: Year 7 places, "
                   "admissions figures, who gets a place, and the test each school uses.")
    jsonld = [{"@context": "https://schema.org", "@type": "CollectionPage", "name": title,
               "url": f"{SITE}/schools/", "description": description, "inLanguage": "en-GB"}, crumb_ld]
    return page(shell, title=title, description=description, path="/schools/",
                body="\n\n".join(out) + "\n" + SEARCH_JS, jsonld=jsonld)


def build_region(region, councils, hubs, others, routes, shell):
    slug = region_slug(region)
    trail = [("Home", "/"), ("Schools", "/schools/"), (region, f"/schools/{slug}/")]
    crumb_html, crumb_ld = crumbs(trail)
    schools = [x for xs in councils.values() for x in xs]
    out = [f"    {crumb_html}",
           f"""    <section class="page-head sch-head">
      <div class="kicker">11+ schools</div>
      <h1 class="section-title">11+ schools in {esc(region)}</h1>
      <p class="section-sub">Guides to {len(schools)} grammar and selective schools in {esc(region)}, by council: places, admissions figures, who gets a place, and the test each one uses.</p>
    </section>"""]
    out.append('    <section class="sch-sec">\n' + "\n".join(council_block(c, xs, hubs.get(c)) for c, xs in councils.items())
               + "\n    </section>")
    tests = [routes[r] for r in sorted({x["exam_route"] for x in schools}) if test_path(routes[r])]
    if tests:
        out.append('    <section class="sch-sec">\n      <h2>The tests</h2>\n      <div class="sch-cards">'
                   + "".join(f'<a class="sch-card" href="{test_path(r)}"><b>{esc(val(r["name"]))}</b>'
                             f'<span>Format, dates, {"pass standard" if ok(r["qualifying_score"]) else "results"} and how to prepare</span></a>' for r in tests)
                   + "</div>\n    </section>")
    out.append('    <section class="sch-sec">\n      <h2>Other regions</h2>\n      <p class="sch-links">'
               + " · ".join(f'<a href="/schools/{region_slug(r)}/">{esc(r)}</a>' for r in others)
               + "</p>\n    </section>")
    out.append(cta_block("Practise for the 11+ with Taco",
                         "Short lessons that teach each topic, then exam-style practice and timed mocks in "
                         "maths, English, verbal and non-verbal reasoning. <b>7-day free trial.</b>"))
    title = f"11+ schools in {region}: grammar school guides | 11+ Test Coach"
    description = (f"11+ guides for {len(schools)} grammar and selective schools in {region}, by council "
                   f"({', '.join(list(councils)[:4])}{' and more' if len(councils) > 4 else ''}). Places, admissions figures and test dates.")
    jsonld = [
        {"@context": "https://schema.org", "@type": "CollectionPage", "name": title,
         "url": f"{SITE}/schools/{slug}/", "description": description, "inLanguage": "en-GB",
         "hasPart": [{"@type": "WebPage", "name": val(x["name"]), "url": f"{SITE}/schools/{x['slug']}/"} for x in schools]},
        crumb_ld]
    return page(shell, title=title, description=description, path=f"/schools/{slug}/",
                body="\n\n".join(out), jsonld=jsonld)


# ---------------------------------------------------------------- sitemap

GENERATED = ("/schools/", f"/{TESTS_DIR}/")


def sitemap_order(entries):
    """One fixed order, whichever builder wrote last: the home page first, then by address."""
    loc = lambda e: re.search(r"<loc>(.*?)</loc>", e).group(1)
    return sorted(entries, key=lambda e: (loc(e).rstrip("/") != SITE, loc(e)))


def sitemap(existing, urls):
    """Keep every entry this script doesn't own; replace the ones it does."""
    keep = [m.group(0) for m in re.finditer(r"  <url>.*?</url>", existing, re.S)
            if not any(g in m.group(0) for g in GENERATED)]
    new = [f"  <url>\n    <loc>{SITE}{path}</loc>\n    <lastmod>{lastmod}</lastmod>\n  </url>"
           for path, lastmod in urls]
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(sitemap_order(keep + new)) + "\n</urlset>\n")


# ---------------------------------------------------------------- main

TODAY = [dt.date.today()]


def build(today):
    TODAY[0] = today
    schools, routes = load()
    shell = read_shell()
    live = sorted((s for s in schools if s.get("publish")), key=lambda s: val(s["name"]))
    for s in live:
        problems = publish_problems(s)
        if problems:
            sys.exit(f"{s['slug']} is set to publish but still needs: {', '.join(problems)}")

    by_area, by_route = defaultdict(list), defaultdict(list)
    for s in live:
        by_area[s["area"]["slug"]].append(s)
        by_route[s["exam_route"]].append(s)
    ctx = {"by_area": by_area, "by_route": by_route}

    files, urls = {}, []
    test_routes = sorted((r for r in routes.values() if r.get("page_slug") and ok(r["name"])),
                         key=lambda r: val(r["name"]))
    for r in test_routes:
        text, lastmod = build_test(r, by_route.get(r["id"], []), schools, shell, today)
        files[f"{TESTS_DIR}/{r['page_slug']}/index.html"] = text
        urls.append((test_path(r), lastmod))
    if test_routes:
        files[f"{TESTS_DIR}/index.html"] = build_tests_index(test_routes, shell)
        urls.insert(0, (f"/{TESTS_DIR}/", max(l for _, l in urls)))

    school_lastmod = {}
    for s in live:
        text, lastmod = build_school(s, routes[s["exam_route"]], ctx, shell, today)
        files[f"schools/{s['slug']}/index.html"] = text
        school_lastmod[s["slug"]] = lastmod
        urls.append((f"/schools/{s['slug']}/", lastmod))

    areas = {s["area"]["slug"]: s["area"] for s in live}
    region_of = {s["area"]["slug"]: s["region"] for s in live}
    missing = {r for r in region_of.values() if r not in REGION_ORDER}
    if missing:
        sys.exit(f"Add these regions to REGION_ORDER: {', '.join(sorted(missing))}")
    by_region = defaultdict(list)
    for slug, area in sorted(areas.items(), key=lambda kv: kv[1]["name"]):
        by_region[region_of[slug]].append((area, by_area[slug]))
    # A council with its own hub keeps it. Councils with only a school or two were
    # pooled under an area named after the region: the region hub replaces that page.
    region_slugs = {region_slug(r) for r in REGION_ORDER}
    hubs = {}
    for slug, area in areas.items():
        if slug in region_slugs:
            continue
        for x in by_area[slug]:
            hubs[council_of(x)] = slug
        siblings = [a for a, _ in by_region[region_of[slug]] if a["slug"] != slug and a["slug"] not in region_slugs]
        files[f"schools/{slug}/index.html"] = build_area(area, by_area[slug], region_of[slug], siblings,
                                                         routes, shell, today)
        urls.append((f"/schools/{slug}/", max(school_lastmod[x["slug"]] for x in by_area[slug])))
    regions = OrderedDict()
    for r in REGION_ORDER:
        xs = sorted((x for x in live if x["region"] == r), key=lambda x: (council_of(x), val(x["name"])))
        if not xs:
            continue
        councils = OrderedDict()
        for x in xs:
            councils.setdefault(council_of(x), []).append(x)
        regions[r] = councils
    for r, councils in regions.items():
        files[f"schools/{region_slug(r)}/index.html"] = build_region(r, councils, hubs, [o for o in regions if o != r],
                                                                     routes, shell)
        urls.append((f"/schools/{region_slug(r)}/", max(school_lastmod[x["slug"]] for xs in councils.values() for x in xs)))
    files["schools/index.html"] = build_index(regions, hubs, test_routes, shell)
    urls.insert(0, ("/schools/", max((l for _, l in urls), default=today.isoformat())))

    return files, sitemap((ROOT / "sitemap.xml").read_text(), urls)


def main():
    check = "--check" in sys.argv
    today = dt.date.today()
    if "--today" in sys.argv:
        today = parse_date(sys.argv[sys.argv.index("--today") + 1])
    files, site_map = build(today)

    expected = {ROOT / k: v for k, v in files.items()}
    expected[ROOT / "sitemap.xml"] = site_map
    stale_files = [p for d in ("schools", TESTS_DIR) if (ROOT / d).exists()
                   for p in (ROOT / d).rglob("index.html") if p not in expected]

    if check:
        diff = [p for p, v in expected.items() if not p.exists() or p.read_text() != v] + stale_files
        if diff:
            print("Out of date (run python3 tools/build_schools.py):")
            for p in diff:
                print("  " + str(p.relative_to(ROOT)))
            sys.exit(1)
        print("School and test pages are up to date.")
        return

    for p in stale_files:
        p.unlink()
        if not any(p.parent.iterdir()):
            p.parent.rmdir()
    for p, v in expected.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(v)
    print(f"Built {len(files)} pages and refreshed sitemap.xml.")


if __name__ == "__main__":
    main()
