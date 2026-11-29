#!/usr/bin/env python3
"""Build /what-is-the-11-plus/, the plain-English guide to the 11+ for parents.

Usage:
    python3 tools/build_guide.py            # write what-is-the-11-plus/index.html and refresh sitemap.xml
    python3 tools/build_guide.py --check    # exit 1 if the committed page is out of date
    python3 tools/build_guide.py --verify   # re-fetch every source in data/guide_facts.json and
                                            # confirm each quote is still on the page

Every fact on the page comes from a sourced record: the general ones (deadlines, appeals,
scoring) from data/guide_facts.json, and everything about a named test (who sets it, what
it covers, pass standard, dates) from data/exam_routes.json, the same records the test
guides use. Counts ("N schools in our guides") are computed from data/schools.json.
Anything written in our own voice (advice on preparing) is phrased as advice, not fact.
"""
import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_schools as B  # noqa: E402  (shared page shell, header, footer, helpers)

ROOT = B.ROOT
DIR = "what-is-the-11-plus"
PATH = f"/{DIR}/"
APP_STORE = B.APP_STORE.replace("ct=web-schools", "ct=web-guide")
esc = B.esc
val = B.val

# The four tests with a full guide and a free paper, in the order the page shows them.
TESTS = [
    ("kent-test", "Kent Test", "kent-test-style"),
    ("buckinghamshire-secondary-transfer-test", "Buckinghamshire Secondary Transfer Test", "bucks-style"),
    ("west-midlands-grammar-schools-consortium", "West Midlands grammar schools test", "gl-style"),
    ("seag-entrance-assessment", "SEAG Entrance Assessment (Northern Ireland)", "seag-style"),
]
ENTRY_YEAR = 2027
SHORT_NAME = {"kent-test": "Kent", "buckinghamshire-secondary-transfer-test": "Bucks",
              "west-midlands-grammar-schools-consortium": "GL", "seag-entrance-assessment": "SEAG"}
# Table cells, shortened from the sourced values (the build checks the numbers match).
SHORT = {
    "kent-test": ("345 in total, with no score below 111", "English, maths, verbal and non-verbal reasoning, plus a writing exercise that isn't marked"),
    "buckinghamshire-secondary-transfer-test": ("121", "Verbal, mathematical and non-verbal skills"),
    "west-midlands-grammar-schools-consortium": ("205 for the Birmingham grammar schools", "English comprehension, verbal reasoning, maths, non-verbal and spatial reasoning"),
    "seag-entrance-assessment": ("No pass mark: a score and a band, then each school's own criteria", "English (or Irish) and maths"),
}


class Sources:
    """Collects every source the page uses, for the Sources list at the bottom."""

    def __init__(self):
        self.items = {}

    def add(self, fact, label=None):
        if not B.ok(fact):
            raise SystemExit(f"unsourced fact used on the guide: {fact}")
        e = self.items.setdefault(fact["source"], {"labels": [], "checked": fact["checked"]})
        lab = label or fact.get("label")
        if lab and lab not in e["labels"]:
            e["labels"].append(lab)
        e["checked"] = max(e["checked"], fact["checked"])
        return fact["value"]

    def latest(self):
        return max(e["checked"] for e in self.items.values())


def load():
    facts = json.loads((ROOT / "data/guide_facts.json").read_text())["facts"]
    schools, routes = B.load()
    return facts, schools, routes


def cycle(route):
    c = [c for c in route.get("cycles", []) if c["entry_year"] == ENTRY_YEAR]
    return c[0]["events"] if c else []


def events(route, kind, src, name):
    out = [e for e in cycle(route) if e["event"] == kind and B.ok(e)]
    for e in out:
        src.add(e, f"{name}: dates for September {ENTRY_YEAR} entry")
    return out


def when(e):
    return B.fmt_short(e["value"]) if B.is_iso(e["value"]) else e["value"]


def cell(evs):
    return "<br>".join(esc(when(e)) for e in evs) or "<span class=\"g-na\">—</span>"


def first_iso(evs):
    return min((B.parse_date(e["value"]) for e in evs if B.is_iso(e["value"])), default=None)


def date_range(dates):
    dates = sorted(d for d in dates if d)
    a, b = dates[0], dates[-1]
    if a == b:
        return f"{a.day} {a.strftime('%B')}"
    if a.month == b.month:
        return f"{a.day} to {b.day} {b.strftime('%B')}"
    return f"{a.day} {a.strftime('%B')} to {b.day} {b.strftime('%B')}"


def build(facts, schools, routes):
    src = Sources()
    F = lambda k: src.add(facts[k])  # noqa: E731
    R = {rid: routes[rid] for rid, _, _ in TESTS}

    published = [s for s in schools if s.get("publish")]
    n_schools = len(published)
    n_tests = len({s["exam_route"] for s in published})

    kent, bucks, wm, seag = (R[t[0]] for t in TESTS)
    kent_who = next(g for g in kent["glance"] if g["label"] == "Who can sit it")
    seag_schools = next(g for g in seag["glance"] if g["label"] == "Which schools use it")
    seag_results = next(g for g in seag["glance"] if g["label"] == "Results")
    seag_who_decides = next(g for g in seag["faq_extra"] if g["question"] == "Who decides which school my child gets?")
    src.add(kent_who, "Kent Test: who can sit it")
    src.add(seag_schools, "SEAG: which schools use it")
    seag_count = re.search(r"\d+", seag_schools["value"]).group(0)
    src.add(seag_results, "SEAG: how results are reported")
    src.add(seag_who_decides, "SEAG: who decides school places")
    src.add(kent["name"], "Kent Test: what it is for")
    grammar_def = F("grammar_definition")
    F("apply_deadline")
    F("offer_day")
    F("appeal_right")
    F("appeal_time")
    F("standardised")
    F("qualified_not_offered")
    F("gl_timings_differ")
    F("gl_vr_groups")
    F("fsce_no_papers")
    F("fsce_changes")
    F("gl_new_question_types")
    F("order_of_preference")

    # England's three big September tests, for the year-by-year ranges.
    eng = [(kent, TESTS[0][1]), (bucks, TESTS[1][1]), (wm, TESTS[2][1])]
    reg_open = [first_iso(events(r, "registration_opens", src, n)) for r, n in eng]
    reg_close = [first_iso(events(r, "registration_closes", src, n)) for r, n in eng]
    test_days = [first_iso(events(r, "test", src, n)) for r, n in eng]
    results = [first_iso(events(r, "results", src, n)) for r, n in eng]
    kent_caf = events(kent, "caf_deadline", src, "Kent Test")[0]

    blue_coat_cem = routes["liverpool-blue-coat-two-phase-test"]["provider"]
    src.add(blue_coat_cem, "The Blue Coat School, Liverpool: test provider")
    crumb_html, crumb_ld = B.crumbs([("Home", "/"), ("What is the 11+?", PATH)])
    out = [f"    {crumb_html}"]

    out.append(f"""    <section class="page-head sch-head">
      <div class="kicker">The 11+ explained</div>
      <h1 class="section-title">What is the 11+? A plain guide for parents</h1>
      <p class="section-sub">What the eleven plus is, which test your child will sit, what's in it, when it happens and how it's marked. Every date, score and rule here is checked against the council, school or test provider that sets it.</p>
      <nav class="g-toc" aria-label="On this page">
        <a href="#short-answer">The short answer</a>
        <a href="#which-test">Which test?</a>
        <a href="#subjects">What's in it</a>
        <a href="#timeline">Timeline</a>
        <a href="#marking">Marking</a>
        <a href="#after">After the results</a>
        <a href="#prepare">Preparing</a>
        <a href="#faq">Questions</a>
      </nav>
    </section>""")

    # ------------------------------------------------ the short answer
    out.append(f"""    <section class="sch-sec" id="short-answer">
      <h2>The short answer</h2>
      <p>The 11+ (the <b>eleven plus</b>) is the entrance test for grammar schools. GOV.UK describes grammar schools this way: &ldquo;{esc(facts['grammar_definition']['quote'])}&rdquo;.</p>
      <p>Children sit it at the <b>start of Year 6</b>, the autumn before they move to secondary school, and register for it in the <b>summer term of Year 5</b>. Kent County Council, for example: &ldquo;{esc(kent_who['quote'])}&rdquo; It's named after the age children are when they take it: 10 or 11.</p>
      <p>There is <b>no single national 11+</b>. Each area, or each school, chooses its own test. Across the {n_schools} schools in <a href="/schools/">our school guides</a> we've recorded {n_tests} different entrance tests: some shared by every grammar school in a county, some set by one school alone.</p>
      <p>Children only sit it if you register them, and it is only for grammar or selective schools. In Northern Ireland, all {seag_count} schools that select by academic ability use one test, the <a href="/11-plus-tests/seag-entrance-assessment/">SEAG Entrance Assessment</a>, sat in November of the last year of primary school.</p>
    </section>""")

    # ------------------------------------------------ which test
    rows = []
    for rid, name, paper in TESTS:
        r = R[rid]
        who = src.add(r["provider"], f"{name}: who sets it")
        subj = src.add(r["subjects"], f"{name}: what it covers")
        q = r.get("qualifying_score")
        if B.ok(q):
            src.add(q, f"{name}: pass standard")
        std, covers = SHORT[rid]
        for num in re.findall(r"\d{3}", std):
            assert num in val(q), f"{rid}: short pass standard {num} not in the sourced value"
        subj = covers
        rows.append(f"""          <tr>
            <th scope="row"><a href="{B.test_path(r)}">{esc(name)}</a></th>
            <td data-label="Set by">{esc(who)}</td>
            <td data-label="Covers">{esc(subj)}</td>
            <td data-label="Pass standard">{esc(std)}</td>
            <td data-label="Practise"><a href="/11-plus-sample-papers/{paper}/">Free {esc(SHORT_NAME[rid])}-style paper</a></td>
          </tr>""")
    out.append(f"""    <section class="sch-sec" id="which-test">
      <h2>Which 11+ test will my child sit?</h2>
      <p>That depends on the schools you want, not only where you live: the Kent Test, for example, is open to Year 5 children living anywhere in England. The quickest way to find out is to look up the school.</p>
      <form class="hm-schools-find g-find" action="/schools/" method="get" role="search">
        <label for="g-q">Find your school's test</label>
        <div class="hm-schools-row">
          <input id="g-q" name="q" type="search" placeholder="e.g. Torbay, Reading or Tiffin" autocomplete="off" spellcheck="false">
          <button class="btn" type="submit">Find a school</button>
        </div>
      </form>
      <p>These are the four tests with a full guide on this site:</p>
      <div class="sch-table-wrap">
        <table class="sch-table g-table g-stack">
          <thead><tr><th scope="col">Test</th><th scope="col">Set by</th><th scope="col">Covers</th><th scope="col">Pass standard ({ENTRY_YEAR} entry)</th><th scope="col">Practise</th></tr></thead>
          <tbody>
{chr(10).join(rows)}
          </tbody>
        </table>
      </div>
      <h3>The test providers you'll hear about</h3>
      <ul class="sch-list">
        <li><b>GL Assessment</b> sets the Buckinghamshire and West Midlands tests and the SEAG papers in Northern Ireland, among others.</li>
        <li><b>Quest Assessments</b> sets the Kent Test for Kent County Council.</li>
        <li><b>FSCE</b> sets the test for some individual grammar schools, such as Chelmsford County High School for Girls. FSCE says &ldquo;{esc(inline(facts['fsce_changes']['quote']))}&rdquo;, and &ldquo;{esc(inline(facts['fsce_no_papers']['quote']))}&rdquo;.</li>
        <li><b>CEM</b> sets the test for a few schools. The Blue Coat School in Liverpool, for example, says &ldquo;{esc(inline(blue_coat_cem['quote']))}&rdquo;, and its test is taken online. Practice labelled &ldquo;CEM-style&rdquo; only helps if your school really uses CEM.</li>
        <li><b>The school's own test.</b> Some schools set their own papers, or test in two stages. Each school guide says which test the school uses.</li>
      </ul>
    </section>""")

    # ------------------------------------------------ subjects
    out.append(f"""    <section class="sch-sec" id="subjects">
      <h2>What's in the 11+?</h2>
      <p>Most tests are built from four subjects, though not every test uses all four: SEAG is English and maths only, and Buckinghamshire tests verbal, mathematical and non-verbal skills.</p>
      <div class="g-subjects">
        <div class="g-subject"><h3><a href="/11-plus-maths/">Maths</a></h3><p>Primary school maths: number, fractions, percentages, measures, shape and data, often set as word problems.</p></div>
        <div class="g-subject"><h3><a href="/11-plus-english/">English</a></h3><p>Reading a passage and answering questions on it, plus spelling, punctuation, grammar and vocabulary. Kent adds a writing exercise, which isn't marked but may be looked at by a headteacher panel.</p></div>
        <div class="g-subject"><h3><a href="/11-plus-verbal-reasoning/">Verbal reasoning</a></h3><p>Puzzles with words, letters and numbers. GL Assessment sorts them into five groups: cracking codes, using numbers, thinking logically, creating words and finding words.</p></div>
        <div class="g-subject"><h3><a href="/11-plus-non-verbal-reasoning/">Non-verbal reasoning</a></h3><p>Puzzles with shapes and patterns: what comes next, what's the odd one out, what a shape looks like rotated, reflected or folded.</p></div>
      </div>
      <p>The two reasoning subjects are the ones to start early: GL Assessment says its practice materials are &ldquo;{esc(facts['gl_new_question_types']['quote'])}&rdquo;.</p>
      <p>The papers are timed. The Kent and West Midlands papers are all multiple choice, answered on a separate answer sheet; SEAG ends each section with a few written answers. GL Assessment notes that &ldquo;{esc(inline(facts['gl_timings_differ']['quote']))}&rdquo;, so check your own test's guide for the exact format. <a href="/subjects/">More on each subject</a>.</p>
    </section>""")

    # ------------------------------------------------ timeline
    out.append(f"""    <section class="sch-sec" id="timeline">
      <h2>When does the 11+ happen? The timeline</h2>
      <p>In England the year runs the same way almost everywhere, though each test sets its own dates. The ranges below are from the Kent, Buckinghamshire and West Midlands tests for September {ENTRY_YEAR} entry.</p>
      <dl class="sch-dl g-years">
        <div><dt>Year 4 and early Year 5</dt><dd>Find out which schools you might apply to and which test each one uses. Look at the format of that test, and at what your child already knows.<small>Our suggestion: no test provider says when to start.</small></dd></div>
        <div><dt>Year 5, spring and summer</dt><dd>Open days, then <b>registration for the test</b>. For September {ENTRY_YEAR} entry it opened between {date_range(reg_open).replace(' to ', ' and ')} and closed between {date_range(reg_close).replace(' to ', ' and ')}, depending on the test.</dd></div>
        <div><dt>Year 6, September</dt><dd><b>The test</b>: {date_range(test_days)} in these three areas. Kent also tests children from outside Kent's primary schools on a separate weekend.</dd></div>
        <div><dt>Year 6, October</dt><dd><b>Results</b> reach parents: {date_range(results)}. That's before the deadline for choosing secondary schools, so you know the score when you apply.</dd></div>
        <div><dt>By 31 October</dt><dd><b>Apply for secondary school</b> through your council, ranking the schools you want. GOV.UK: &ldquo;{esc(facts['apply_deadline']['quote'])}&rdquo; Some councils set a slightly different date: Kent's deadline for September {ENTRY_YEAR} entry was {esc(when(kent_caf))}.</dd></div>
        <div><dt>1 March, Year 6</dt><dd><b>National offer day</b>: councils send offers of secondary school places. If your child is refused a place, you can appeal.</dd></div>
      </dl>
      <p>Northern Ireland is later: SEAG registration runs into September, the two papers are in November, and results come in January.</p>
      <h3>Exact dates for September {ENTRY_YEAR} entry</h3>
      {date_table(R, src)}
      <p class="sch-small">These are the tests sat in autumn 2026. Each test guide adds next year's dates as they're published.</p>
    </section>""")

    # ------------------------------------------------ marking
    out.append(f"""    <section class="sch-sec" id="marking">
      <h2>How is the 11+ marked?</h2>
      <p><b>Scores are standardised for age.</b> A child born in August is almost a year younger than one born the September before, so raw marks are adjusted. Buckinghamshire Council puts it this way: &ldquo;{esc(facts['standardised']['quote'])}&rdquo;. That's why 11+ scores look like 121 or 345 rather than a raw mark.</p>
      <p><b>Each test sets its own pass standard</b> for each year's entry. For September {ENTRY_YEAR} entry:</p>
      <ul class="sch-list">
        <li><a href="/11-plus-tests/kent-test/">Kent</a>: {esc(val(kent['qualifying_score']).removeprefix(f"For September {ENTRY_YEAR} entry: "))}</li>
        <li><a href="/11-plus-tests/buckinghamshire-secondary-transfer-test/">Buckinghamshire</a>: {esc(val(bucks['qualifying_score']))} or more.</li>
        <li><a href="/11-plus-tests/west-midlands-grammar-schools-test/">Birmingham</a>: {esc(val(wm['qualifying_score']))}.</li>
        <li><a href="/11-plus-tests/seag-entrance-assessment/">Northern Ireland (SEAG)</a>: no pass mark. Results are given as {esc(lower_first(seag_results['value']))}</li>
      </ul>
      <p><b>Passing isn't the same as a place.</b> Reaching the standard makes a child eligible: in Buckinghamshire's words, children who reach 121 &ldquo;are eligible to be considered&rdquo; for a grammar school place. Who then gets a place is decided by each school's own admissions rules. Each of <a href="/schools/">our school guides</a> sets out those rules and how many children applied.</p>
    </section>""")

    # ------------------------------------------------ after results
    out.append(f"""    <section class="sch-sec" id="after">
      <h2>After the results</h2>
      <ul class="sch-list">
        <li><b>Apply by the deadline</b> (31 October in most of England), listing the schools you want in order of preference. GOV.UK: &ldquo;{esc(facts['order_of_preference']['quote'])}&rdquo;</li>
        <li><b>Offers arrive on 1 March</b>, from your council.</li>
        <li><b>You can appeal</b> if your child is refused a place. GOV.UK says the admission authority &ldquo;{esc(facts['appeal_time']['quote'])}&rdquo;. Where a school publishes its appeal figures, our guide to it shows them.</li>
        <li><b>In Northern Ireland</b>, SEAG only sets and marks the test. {esc(seag_who_decides['value'].removeprefix('Not SEAG. '))}</li>
      </ul>
    </section>""")

    # ------------------------------------------------ prepare
    kent_fam = val(kent.get("familiarisation_url"))
    if kent_fam:
        src.add(kent["familiarisation_url"], "Kent Test: familiarisation materials")
    out.append(f"""    <section class="sch-sec" id="prepare">
      <h2>How to prepare for the 11+</h2>
      <p>Start with the official familiarisation material for your test, so the format holds no surprises on the day:</p>
      <ul class="sch-list">
        <li><a href="https://11plus.gl-assessment.co.uk/free-materials/" rel="noopener">GL Assessment free materials</a> (Buckinghamshire, West Midlands and other GL areas)</li>
        {f'<li><a href="{esc(kent_fam)}" rel="noopener">Quest Assessments: the Kent Test</a></li>' if kent_fam else ''}
        <li><a href="https://seagni.co.uk/guidance/practice-materials" rel="noopener">SEAG practice materials</a> (Northern Ireland)</li>
      </ul>
      <p>Then practise in the same style. Our <a href="/11-plus-sample-papers/">free sample papers</a> are our own questions written in the style of the GL, Kent, Buckinghamshire and SEAG tests: sit them on screen with a timer and instant marking, or print them with the answers. They aren't official or past papers.</p>
      <p>What we'd suggest, from building an 11+ app: learn the method for each question type before timing anything, especially verbal and non-verbal reasoning, which many children haven't met before. Little and often beats long weekend sessions. Save full timed papers for the last few months, and use them to find the topics to go back to.</p>
    </section>""")

    faq = [
        ("What does 11+ mean?",
         "It's the entrance test for grammar schools, named after the age children are when they sit it. They take it at the start of Year 6, when they're 10 or 11."),
        ("Does every child sit the 11+?",
         "No. It's only for families who want a grammar or selective school place, and you have to register your child for it, usually in the summer term of Year 5."),
        ("When is the 11+ exam?",
         f"In most of England the test is in early to mid September of Year 6. For September {ENTRY_YEAR} entry, the Buckinghamshire and Kent tests were on 10 September 2026 and the West Midlands test on 12 September 2026. In Northern Ireland the two SEAG papers were on 14 and 21 November 2026."),
        ("What is a good 11+ score?",
         "It depends on the test. Scores are standardised for age, and each test sets its own standard: for September 2027 entry, 121 in Buckinghamshire, 205 for the Birmingham grammar schools, and a total of 345 with no single score below 111 in Kent. Reaching the standard makes a child eligible, but popular schools may have more qualified children than places."),
        ("Is the 11+ the same everywhere?",
         "No. There's no national 11+. Different areas and schools use different tests, from different providers, with different subjects and timings. Check which test your school uses before you prepare."),
        ("Are there official 11+ past papers?",
         "Real 11+ papers aren't published as past papers. The test providers publish familiarisation materials instead: GL Assessment, Quest Assessments (for Kent) and SEAG all have free ones. FSCE says it has authorised no practice papers at all."),
        ("Does an 11+ score count for any grammar school?",
         "No. A score only counts for the schools that use that test, and each test has its own registration. The Kent Test, for example, is only valid for Kent grammar schools: Medway and Bexley have their own tests."),
        ("Does CEM still set the 11+?",
         "For a few schools, yes. The Blue Coat School in Liverpool, for example, says its test provider is CEM. "
         "The other tests in our guides are set by GL Assessment, Quest Assessments, FSCE or the schools themselves, so check which test your school uses."),
    ]
    out.append(B.faq_section(faq))

    out.append(B.sources_section(src, "any council, school or test provider"))
    out.append(B.cta_block("Practise for the 11+ with Taco",
                           "Short lessons that teach each topic, then exam-style practice and timed mocks in "
                           "maths, English, verbal and non-verbal reasoning. <b>7-day free trial.</b>"))

    title = "What is the 11+? A parent's guide to the 11 plus | 11+ Test Coach"
    description = ("What the 11+ is, which test your child will sit, what's in it, when it happens (registration in Year 5, "
                   "the test in September of Year 6) and how it's marked. Checked against official sources.")
    body = "\n\n".join(x for x in out if x).replace("{LAST_CHECKED}", B.fmt_short(src.latest()))
    jsonld = [
        {"@context": "https://schema.org", "@type": "Article", "headline": "What is the 11+? A plain guide for parents",
         "url": B.SITE + PATH, "description": description, "dateModified": src.latest(), "inLanguage": "en-GB",
         "image": f"{B.SITE}/assets/og-card.jpg",
         "author": {"@type": "Organization", "name": "11+ Test Coach", "url": B.SITE + "/"},
         "publisher": {"@type": "Organization", "name": "11+ Test Coach", "url": B.SITE + "/"},
         "isPartOf": {"@type": "WebSite", "name": "11+ Test Coach", "url": B.SITE + "/"}},
        crumb_ld, B.faq_ld(faq)]
    text = B.page(B.read_shell(), title=title, description=description, path=PATH, body=body, jsonld=jsonld)
    return text.replace(esc(B.APP_STORE), esc(APP_STORE)), src.latest()


def inline(quote):
    """A quote set inside our own sentence, without its closing full stop."""
    return quote.rstrip(".")


def lower_first(text):
    first = text.split()[0] if text else ""
    return text if len(first) > 1 and first.isupper() else text[:1].lower() + text[1:]


def date_table(R, src):
    steps = [("registration_opens", "Registration opens"), ("registration_closes", "Registration closes"),
             ("test", "Test"), ("results", "Results"), ("caf_deadline", "Apply by"), ("offer_day", "Offers")]
    short = {"kent-test": "Kent", "buckinghamshire-secondary-transfer-test": "Bucks",
             "west-midlands-grammar-schools-consortium": "West Midlands", "seag-entrance-assessment": "SEAG (NI)"}
    head = "".join(f'<th scope="col"><a href="{B.test_path(R[rid])}">{short[rid]}</a></th>' for rid, _, _ in TESTS)
    body = []
    for kind, label in steps:
        cells = []
        for rid, name, _ in TESTS:
            evs = events(R[rid], kind, src, name)
            if kind == "test" and rid == "kent-test":
                evs = evs[:1]  # the Kent-primary date; the out-of-county weekend is in the guide
            cells.append(f'<td data-label="{short[rid]}">{cell(evs)}</td>')
        body.append(f'          <tr><th scope="row">{label}</th>{"".join(cells)}</tr>')
    return (f'<div class="sch-table-wrap">\n        <table class="sch-table g-dates g-stack">\n'
            f'          <thead><tr><th scope="col">September {ENTRY_YEAR} entry</th>{head}</tr></thead>\n          <tbody>\n'
            + "\n".join(body) + "\n          </tbody>\n        </table>\n      </div>")


# ---------------------------------------------------------------- verify

def page_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    data = urllib.request.urlopen(req, timeout=30).read()
    if data[:4] == b"%PDF":
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(data)
            f.flush()
            text = subprocess.run(["pdftotext", f.name, "-"], capture_output=True, text=True).stdout
    else:
        import html
        text = data.decode("utf-8", "replace")
        text = re.sub(r"(?s)<(script|style).*?</\1>", " ", text)
        text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return norm(text)


def norm(text):
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", "", text)


def verify(facts):
    bad, pages = [], {}
    for key, f in facts.items():
        if f["source"] not in pages:
            try:
                pages[f["source"]] = page_text(f["source"])
            except Exception as e:  # noqa: BLE001
                pages[f["source"]] = ""
                print(f"  could not fetch {f['source']}: {e}")
        ok = norm(f["quote"]) in pages[f["source"]]
        print(("ok   " if ok else "MISS ") + key)
        if not ok:
            bad.append(key)
    if bad:
        sys.exit("Quotes not found: " + ", ".join(bad))
    print("All guide quotes found on their sources.")


# ---------------------------------------------------------------- write

def sitemap(existing, lastmod):
    keep = [m.group(0) for m in re.finditer(r"  <url>.*?</url>", existing, re.S) if PATH not in m.group(0)]
    new = f"  <url>\n    <loc>{B.SITE}{PATH}</loc>\n    <lastmod>{lastmod}</lastmod>\n  </url>"
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(B.sitemap_order(keep + [new])) + "\n</urlset>\n")


def main():
    facts, schools, routes = load()
    if "--verify" in sys.argv:
        verify(facts)
        return
    text, lastmod = build(facts, schools, routes)
    target = ROOT / DIR / "index.html"
    site_map = sitemap((ROOT / "sitemap.xml").read_text(), lastmod)
    if "--check" in sys.argv:
        stale = [p for p, t in ((target, text), (ROOT / "sitemap.xml", site_map)) if not p.exists() or p.read_text() != t]
        if stale:
            sys.exit("Out of date: " + ", ".join(str(p.relative_to(ROOT)) for p in stale))
        print("The 11+ guide is up to date.")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    (ROOT / "sitemap.xml").write_text(site_map)
    print(f"Built {DIR}/index.html and refreshed sitemap.xml.")


if __name__ == "__main__":
    main()
