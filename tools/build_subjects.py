#!/usr/bin/env python3
"""Build the four 11+ subject pages: /11-plus-maths/, /11-plus-english/,
/11-plus-verbal-reasoning/ and /11-plus-non-verbal-reasoning/.

Usage:
    python3 tools/build_subjects.py            # write the four pages and refresh sitemap.xml
    python3 tools/build_subjects.py --check    # exit 1 if a committed page is out of date
    python3 tools/build_subjects.py --verify   # re-fetch every source in data/subject_facts.json
                                               # and confirm each quote is still on it

What each page says about the subject and the tests comes from sourced records only:
data/subject_facts.json (GL Assessment's own descriptions), data/guide_facts.json, and
data/exam_routes.json (which test includes which subject, in the test's own words).
The question types, what they ask and the tips are ours (data/subject_pages.json) and
are written as advice. The example questions are our own, copied from the app's bank by
tools/pick_subject_examples.py, and every page says they aren't official questions.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_schools as B  # noqa: E402  (shared page shell, header, footer, helpers)
import build_guide as G  # noqa: E402  (Sources, verify)

ROOT = B.ROOT
esc = B.esc
LETTERS = "ABCDE"
ORDER = ["maths", "english", "verbal_reasoning", "nvr"]
CT = {"maths": "web-maths", "english": "web-english", "verbal_reasoning": "web-vr", "nvr": "web-nvr"}
TESTS = [("kent-test", "Kent Test"), ("buckinghamshire-secondary-transfer-test", "Buckinghamshire"),
         ("west-midlands-grammar-schools-consortium", "West Midlands"), ("seag-entrance-assessment", "SEAG (Northern Ireland)")]
PLAIN = {"kent-test": "Kent", "buckinghamshire-secondary-transfer-test": "Buckinghamshire",
         "west-midlands-grammar-schools-consortium": "West Midlands", "seag-entrance-assessment": "SEAG"}
PAPER_NAMES = {"gl-style": "GL-style", "kent-test-style": "Kent Test-style", "bucks-style": "Bucks-style", "seag-style": "SEAG-style"}


def load():
    pages = json.loads((ROOT / "data/subject_pages.json").read_text())["subjects"]
    examples = json.loads((ROOT / "data/subject_examples.json").read_text())
    facts = json.loads((ROOT / "data/subject_facts.json").read_text())["facts"]
    facts.update({k: v for k, v in json.loads((ROOT / "data/guide_facts.json").read_text())["facts"].items() if k not in facts})
    routes = {r["id"]: r for r in json.loads((ROOT / "data/exam_routes.json").read_text())}
    papers = json.loads((ROOT / "data/sample_papers.json").read_text())["papers"]
    return pages, examples, facts, routes, papers


def path(page):
    return f"/{page['slug']}/"


def h1_name(page):
    return f"11+ {page['lower']}"


def plus(n):
    """5,445 -> '5,400+' (rounded down, so the claim stays true as the bank changes)."""
    return f"{n // 100 * 100:,}+"


def lead(text):
    """The quote as a sentence of its own, with its first letter capitalised."""
    return text[:1].upper() + text[1:]


# ---------------------------------------------------------------- one example

def example_html(q, key, hide_stem=False):
    lines = q["text"].split("\n")
    rest = "".join(f"<span>{esc(l)}</span>" for l in lines[1:] if l.strip())
    rest = f'\n          <p class="sj-lines">{rest}</p>' if rest else ""
    stem = ""
    if q.get("stem_image") and not hide_stem:
        stem = (f'\n          <img class="sp-stem" src="{q["stem_image"]}" alt="The question picture" '
                f'width="{q["stem_w"]}" height="{q["stem_h"]}" loading="lazy">')
    opts = []
    for i, o in enumerate(q["options"]):
        if o.get("image"):
            body = f'<img src="{o["image"]}" alt="Option {LETTERS[i]}" width="{o["w"]}" height="{o["h"]}" loading="lazy">'
        else:
            body = f"<span>{esc(o['text'])}</span>"
        opts.append(f'<label class="sp-opt"><input type="radio" name="ex-{key}" value="{o["id"]}"><b>{LETTERS[i]}</b>{body}</label>')
    grid = " sp-opts-img" if any(o.get("image") for o in q["options"]) else ""
    right = LETTERS[[o["id"] for o in q["options"]].index(q["answer"])]
    return f"""        <fieldset class="sp-q sj-ex" data-answer="{q['answer']}">
          <legend><span class="sj-try">Try one</span> {esc(lines[0])}</legend>{rest}{stem}
          <div class="sp-opts{grid}">{''.join(opts)}</div>
          <details class="sj-answer"><summary>Show the answer</summary><p><b>Answer: {right}.</b> {esc(q['explanation'])}</p></details>
        </fieldset>"""


EXAMPLE_JS = """<script>
  // Choosing an option marks it and opens the answer. Without JS, "Show the answer" still works.
  document.addEventListener('change', function (e) {
    var q = e.target.closest('.sj-ex');
    if (!q) return;
    var ok = e.target.value === q.dataset.answer;
    q.classList.remove('is-right', 'is-wrong');
    q.classList.add(ok ? 'is-right' : 'is-wrong');
    q.querySelectorAll('.sp-opt').forEach(function (l) {
      l.classList.toggle('is-answer', l.querySelector('input').value === q.dataset.answer);
    });
    var d = q.querySelector('.sj-answer');
    d.open = true;
    d.querySelector('summary').textContent = ok ? 'Right! Here\\u2019s why' : 'Not quite. Here\\u2019s the answer';
  });
</script>"""


def type_html(t, data, lessons_known, subject):
    missing = [l for l in t["lessons"] if l not in lessons_known]
    if missing:
        raise SystemExit(f"{subject} / {t['key']}: no Learn it lesson called {missing}")
    if data["example"]:
        ex = example_html(data["example"], t["key"], t.get("hide_stem", False))  # some app stems just repeat the options
    else:
        ex = f'        <p class="sj-noex">{t["no_example"]}</p>'
    app = f"{data['questions']:,} practice questions" if data["questions"] < 100 else f"{plus(data['questions'])} practice questions"
    if t["lessons"]:
        names = ", ".join(f"“{esc(l)}”" for l in t["lessons"])
        app = f"Learn it {'lesson' if len(t['lessons']) == 1 else 'lessons'} {names}, then {app}"
    return f"""      <article class="sj-type" id="{t['key']}">
        <h3>{esc(t['name'])}</h3>
        <p>{esc(t['what'])}</p>
{ex}
        <p class="sj-tip"><b>Our tip:</b> {esc(t['tip'])}</p>
        <p class="sj-app">In the app: {app}.</p>
      </article>"""


# ---------------------------------------------------------------- the page

def tests_table(page, routes, src, subject):
    rows = []
    for rid, short in TESTS:
        r = routes[rid]
        subs = r["subjects"]
        src.add(subs, f"{r['name']['value']}: subjects")
        i = page["tests"][rid]
        if i is None:
            yes, words = "Not listed", "The subjects it lists: " + "; ".join(subs["value"])
        else:
            words = subs["value"][i]
            yes = "Yes" if names_it(subject, words) else f"Listed as {lower(words)}"
        rows.append(f'          <tr><th scope="row"><a href="{B.test_path(r)}">{esc(short)}</a></th>'
                    f'<td data-label="In the test?">{yes}</td><td data-label="In the test\'s own words">{esc(words)}</td></tr>')
    return (f'      <div class="sch-table-wrap">\n        <table class="sch-table g-table g-stack sj-tests">\n'
            f'          <thead><tr><th scope="col">Test</th><th scope="col">In the test?</th><th scope="col">In the test\'s own words</th></tr></thead>\n'
            f'          <tbody>\n' + "\n".join(rows) + "\n          </tbody>\n        </table>\n      </div>")


def about(subject, page, F, Q, routes, src):
    """The 'what it is' paragraphs, every claim from a sourced record."""
    kent, wm, seag = routes["kent-test"], routes["west-midlands-grammar-schools-consortium"], routes["seag-entrance-assessment"]
    wm_weight = re.search(r"Weighting: ([^.]+)\.", wm["format"]["value"]).group(1)
    src.add(wm["format"], f"{wm['name']['value']}: format")
    weight = f"<p>Tests weight the subjects differently. The West Midlands test, for example, counts {esc(wm_weight)}.</p>"
    if subject in ("maths", "english"):
        seag_item = seag["subjects"]["value"][page["tests"]["seag-entrance-assessment"]]
        src.add(seag["subjects"], f"{seag['name']['value']}: subjects")
        topics = and_list([t.strip() for t in seag_item.split(":", 1)[1].split(",")])
        extra = ""
        if subject == "english":
            writing = kent["subjects"]["value"][4]
            src.add(kent["subjects"], f"{kent['name']['value']}: subjects")
            extra = f" The Kent Test also includes {esc(lower(writing).replace(' (not marked)', ', which isn’t marked'))}."
        return f"""      <p>GL Assessment, which sets many 11+ tests, says its {page['lower']} tests are {esc(lower(G.inline(F('gl_english_maths_curriculum')))).replace('english and maths tests are ', '')}. So most of the content is familiar from school; the challenge is answering quickly and accurately in a timed test.</p>
      <p>The SEAG test in Northern Ireland, for example, lists its {page['lower']} as {esc(topics)}.{extra}</p>
      {weight}"""
    if subject == "verbal_reasoning":
        return f"""      <p>GL Assessment, which sets many 11+ tests, describes it like this: “{esc(Q('gl_vr_definition'))}” In practice the questions are about {esc(G.inline(Q('gl_vr_words')).split('manipulation of ', 1)[1])}: codes, sequences, hidden words, word meanings and logic puzzles.</p>
      <p>GL's own booklet says “{esc(G.inline(Q('gl_vr_ability')))}”, and that children “{esc(G.inline(Q('gl_new_question_types')).split('as children ', 1)[1])}”. So it pays to learn each question type before the test.</p>
      {weight}"""
    return f"""      <p>GL Assessment, which sets many 11+ tests, describes it as a test of “{esc(G.inline(Q('gl_nvr_definition')).split('which tests ', 1)[1])}”. Its booklet says the questions are designed to “{esc(Q('gl_nvr_skills'))}”.</p>
      <p>GL's booklet also says “{esc(G.inline(Q('gl_nvr_ability')))}”, and that children “{esc(G.inline(Q('gl_new_question_types')).split('as children ', 1)[1])}”, so it pays to learn each question type first.</p>
      {weight}"""


MATCH = {"maths": "math", "english": "english", "verbal_reasoning": "verbal reasoning", "nvr": "non-verbal"}


def names_it(subject, words):
    return MATCH[subject] in words.lower()


def status(subject, page, routes):
    """Tests that name the subject, tests that list something close, and tests that don't list it."""
    yes, near, no = [], [], []
    for rid, _ in TESTS:
        short = PLAIN[rid]
        i = page["tests"][rid]
        if i is None:
            no.append(short)
        elif names_it(subject, routes[rid]["subjects"]["value"][i]):
            yes.append(short)
        else:
            near.append((short, routes[rid]["subjects"]["value"][i]))
    return yes, near, no


def and_list(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def lower(text):
    return text[:1].lower() + text[1:]


def types_intro(subject, F):
    if subject == "verbal_reasoning":
        groups = F("gl_vr_groups").split(": ", 1)[1].rstrip(".")
        return (f"GL Assessment's familiarisation booklet sorts verbal reasoning questions into five groups: {esc(groups)}. "
                "These are the question types inside them that we teach, each with one of our own questions to try.")
    if subject == "nvr":
        groups = F("gl_nvr_groups").split(": ", 1)[1].rstrip(".")
        return (f"GL Assessment's familiarisation booklet sorts non-verbal reasoning questions into three groups: {esc(groups)}. "
                "These are the question types inside them that we teach, each with one of our own questions to try.")
    return f"These are the {'topics' if subject == 'maths' else 'question types'} our {'maths' if subject == 'maths' else 'English'} practice covers, each with one of our own questions to try."


PRACTISE = {
    "maths": [
        "Make sure the basics are fast: times tables, number bonds, and the four operations with whole numbers and decimals. Most 11+ maths questions are a familiar calculation with a twist, and a child who has to stop and work out 7 × 8 runs out of time.",
        "Then work topic by topic. When an answer is wrong, find the step that went wrong rather than just the right answer, and come back to the same kind of question a few days later.",
    ],
    "english": [
        "Reading is the foundation. A wide mix of books, including older classics, non-fiction and poetry, builds the vocabulary that comprehension, synonym and cloze questions test.",
        "Alongside that, practise spelling, punctuation and grammar as short, regular drills, and keep a list of the words and rules your child gets wrong.",
    ],
    "verbal_reasoning": [
        "Learn one question type at a time, slowly and untimed, until your child can explain the method. Only then start timing it.",
        "Keep the alphabet in mind: many code and sequence questions get much quicker once your child knows each letter's position. Wide reading helps the word-based types too.",
    ],
    "nvr": [
        "Learn one question type at a time, and check one feature at a time: shape, size, shading, direction, number of sides, position.",
        "For folding, nets and cubes, use real paper, scissors and building blocks. Seeing it happen once makes the rule easy to remember.",
    ],
}


def faqs(subject, page, F, routes):
    seag, kent = routes["seag-entrance-assessment"], routes["kent-test"]
    yes, near, no = status(subject, page, routes)
    every = f"Not always. GL Assessment says {lower(G.inline(F('gl_subjects_vary')).replace('Tests will vary because ', ''))}. "
    every += (f"All four tests in our guides include {page['lower']}." if len(yes) == 4 else
              f"Of the four tests in our guides, the {and_list(yes)} tests include {page['lower']}.")
    every += "".join(f" The {n} test lists {lower(w)}." for n, w in near)
    every += "".join(f" The {n} test doesn't list it." for n in no)
    if subject == "maths":
        return [
            ("What maths is in the 11+?", f"GL Assessment says its maths tests are based mainly around curriculum content reached during the early part of Year 6. The topics on this page are the ones our maths questions cover: number and place value, the four operations, fractions and percentages, money, time, measurement, shape, sequences, averages and word problems."),
            ("Is maths in every 11+ test?", every),
            ("How can I help my child with 11+ maths at home?", " ".join(PRACTISE["maths"])),
        ]
    if subject == "english":
        return [
            ("What is in the 11+ English test?", f"It depends on the test. The Kent Test lists “{kent['subjects']['value'][0]}”, the West Midlands test “{routes['west-midlands-grammar-schools-consortium']['subjects']['value'][0]}”, and SEAG “{seag['subjects']['value'][0].split(': ', 1)[1]}”. The question types on this page cover all of these."),
            ("Is English in every 11+ test?", every),
            ("Is there a writing test in the 11+?", f"It depends on the test. The Kent Test includes {lower(kent['subjects']['value'][4]).replace(' (not marked)', ', which isn’t marked')}. The West Midlands test has no writing: every question is multiple choice, answered on a separate answer sheet."),
            ("How can I help my child with 11+ English at home?", " ".join(PRACTISE["english"])),
        ]
    if subject == "verbal_reasoning":
        return [
            ("What is verbal reasoning in the 11+?", f"GL Assessment says: “{F('gl_vr_definition')}” The questions involve words, letters and numbers: codes, sequences, hidden words, word meanings and logic puzzles."),
            ("Can you prepare for verbal reasoning?", f"Yes. GL Assessment itself recommends that children familiarise themselves with the multiple-choice layout of the test, its content and examples of the question types, and publishes free familiarisation materials. It says they're particularly useful for verbal reasoning, because children may not have met these question types before."),
            ("Is verbal reasoning in every 11+ test?", every),
            ("What's the difference between verbal reasoning and English?", "English tests reading, vocabulary, spelling, punctuation and grammar. Verbal reasoning uses words and letters as puzzles: cracking codes, finding hidden words and spotting patterns."),
        ]
    return [
        ("What is non-verbal reasoning in the 11+?", f"GL Assessment describes it as a test of problem-solving using pictures and shapes. Questions show shapes and patterns, and ask what comes next, what's the odd one out, or what a shape looks like when it's turned, reflected or folded."),
        ("Can you prepare for non-verbal reasoning?", "Yes. GL Assessment itself recommends that children familiarise themselves with the multiple-choice layout of the test, its content and examples of the question types, and publishes free familiarisation materials. It says they're particularly useful for non-verbal reasoning, because children may not have met these question types before."),
        ("Is non-verbal reasoning in every 11+ test?", every),
        ("Is spatial reasoning the same as non-verbal reasoning?", "They overlap. The West Midlands test lists “non-verbal and spatial reasoning” together. On this page, the spatial types are the ones about turning, reflecting, folding and viewing shapes, such as rotations, nets, folding and block views."),
    ]


def build_page(subject, pages, examples, facts, routes, papers, shell):
    page, ex = pages[subject], examples[subject]
    src = G.Sources()
    F = lambda k: src.add(facts[k])  # noqa: E731
    me = path(page)
    Q = lambda k: (src.add(facts[k]), facts[k]["quote"])[1]  # noqa: E731  (exact words, for quote marks)

    crumb_html, crumb_ld = B.crumbs([("Home", "/"), ("Subjects", "/subjects/"), (h1_name(page), me)])
    out = [f"    {crumb_html}"]
    title_h1 = f"11+ {page['lower']}: {'topics' if subject == 'maths' else 'question types'}, examples and tips"
    n_types = len(page["types"])
    out.append(f"""    <section class="page-head sch-head">
      <div class="kicker"><span class="chip" style="--chip:{page['chip']}">{esc(page['name'])}</span></div>
      <h1 class="section-title">{esc(title_h1)}</h1>
      <p class="section-sub">What 11+ {page['lower']} is, which tests include it, and the {n_types} {'topics' if subject == 'maths' else 'question types'} we teach, each with one of our own example questions to try, an explanation and a tip.</p>
      <nav class="g-toc" aria-label="On this page">
        <a href="#about">What it is</a>
        <a href="#tests">Which tests</a>
        <a href="#types">{'Topics' if subject == 'maths' else 'Question types'}</a>
        <a href="#practise">How to practise</a>
        <a href="#faq">Questions</a>
      </nav>
    </section>""")

    out.append(f"""    <section class="sch-sec" id="about">
      <h2>What is 11+ {page['lower']}?</h2>
{about(subject, page, F, Q, routes, src)}
    </section>""")

    kent_reasoning = ""
    if subject in ("verbal_reasoning", "nvr"):
        kent_reasoning = (f'\n      <p>In the Kent Test, the reasoning paper “{esc(lower(G.inline(routes["kent-test"]["subjects"]["quote"]).replace("It will contain ", "contains ")))}”.</p>')
    out.append(f"""    <section class="sch-sec" id="tests">
      <h2>Which 11+ tests include {page['lower']}?</h2>
      <p>There's no single national 11+, and each test chooses its own subjects. Here's what the four tests in our guides list.</p>
{tests_table(page, routes, src, subject)}{kent_reasoning}
      <p>Not sure which test your child will sit? <a href="/schools/">Find your school</a> or read <a href="/what-is-the-11-plus/">what the 11+ is</a>.</p>
    </section>""")

    toc = "".join(f'<a href="#{t["key"]}">{esc(t["name"])}</a>' for t in page["types"])
    cards = "\n".join(type_html(t, ex["types"][t["key"]], set(ex["lessons"]), subject) for t in page["types"])
    out.append(f"""    <section class="sch-sec" id="types">
      <h2>{'11+ maths topics' if subject == 'maths' else f'11+ {page["lower"]} question types'}, with examples</h2>
      <p>{types_intro(subject, F)} Pick an answer to check it. These are our own questions in the style of the 11+, not official or past papers.</p>
      <nav class="sj-index" aria-label="{'Topics' if subject == 'maths' else 'Question types'}">{toc}</nav>
{cards}
    </section>""")

    mine = [p for p in papers if any(s["pick"]["subject"] == page["paper_subject"] for s in p["sections"])]
    paper_links = ", ".join(f'<a href="/11-plus-sample-papers/{p["slug"]}/">{PAPER_NAMES[p["slug"]]}</a>' for p in mine)
    gl_free = facts["gl_familiarise"]["source"]
    src.add(facts["gl_familiarise"])
    kent_fam = routes["kent-test"]["familiarisation_url"]
    src.add(kent_fam, "Kent Test: familiarisation materials")
    seag_bit = ""
    if page["tests"]["seag-entrance-assessment"] is not None:
        seag_fam = routes["seag-entrance-assessment"]["familiarisation_url"]
        src.add(seag_fam, "SEAG: free practice papers")
        seag_bit = f', and <a href="{esc(seag_fam["value"])}" rel="noopener">SEAG</a> publishes free practice papers'
    adv = "\n".join(f"      <p>{esc(p)}</p>" for p in PRACTISE[subject])
    out.append(f"""    <section class="sch-sec" id="practise">
      <h2>How to practise 11+ {page['lower']}</h2>
      <p><b>What we'd suggest, from building an 11+ app:</b></p>
{adv}
      <p>Save full timed papers for the last few months, and use them to find the {'topics' if subject == 'maths' else 'question types'} to go back to.</p>
      <p><b>Free practice:</b> every one of our free sample papers with {'an' if subject == 'english' else 'a'} {page['lower']} section can be sat on screen with instant marking or printed with the answers: {paper_links}. The test providers also publish free familiarisation materials: <a href="{esc(gl_free)}" rel="noopener">GL Assessment</a>, <a href="{esc(kent_fam['value'])}" rel="noopener">Quest Assessments for the Kent Test</a>{seag_bit}.</p>
      <p><b>In the app:</b> {len(ex['lessons'])} Learn it lessons teach each {page['lower']} {'topic' if subject == 'maths' else 'question type'} with a picture and a worked example, then {plus(ex['questions'])} practice questions adapt to your child, with every answer explained. <a href="/subjects/">See all four subjects</a>.</p>
    </section>""")

    faq = faqs(subject, page, F, routes)
    out.append(B.faq_section(faq))
    others = " · ".join(f'<a href="{path(pages[s])}">{esc(h1_name(pages[s]))}</a>' for s in ORDER if s != subject)
    out.append(f"""    <section class="sch-sec">
      <h2>The other 11+ subjects</h2>
      <p class="sj-others">{others}</p>
    </section>""")
    out.append(B.sources_section(src, "any council, school or test provider"))
    out.append(B.cta_block(f"Learn every {page['lower']} {'topic' if subject == 'maths' else 'question type'} with Taco",
                           f"Short lessons that teach each {'topic' if subject == 'maths' else 'question type'}, then exam-style practice and timed mocks, "
                           "with Parent Mode showing what to work on next. <b>7-day free trial.</b>"))
    out.append(EXAMPLE_JS)

    title = f"11+ {page['name'].title().replace('Non-Verbal', 'Non-Verbal')}: {'Topics' if subject == 'maths' else 'Question Types'}, Examples and Tips | 11+ Test Coach"
    description = (f"Every 11+ {page['lower']} {'topic' if subject == 'maths' else 'question type'} explained, with a free example question for each, "
                   f"an explanation and a tip, plus which tests include {page['lower']}.")
    body = "\n\n".join(x for x in out if x)
    jsonld = [
        {"@context": "https://schema.org", "@type": "Article", "headline": title_h1,
         "url": B.SITE + me, "description": description, "dateModified": src.latest(), "inLanguage": "en-GB",
         "image": f"{B.SITE}/assets/og-card.jpg",
         "author": {"@type": "Organization", "name": "11+ Test Coach", "url": B.SITE + "/"},
         "publisher": {"@type": "Organization", "name": "11+ Test Coach", "url": B.SITE + "/"},
         "isPartOf": {"@type": "WebSite", "name": "11+ Test Coach", "url": B.SITE + "/"}},
        crumb_ld, B.faq_ld(faq)]
    text = B.page(shell, title=title, description=description, path=me, body=body, jsonld=jsonld)
    store = B.APP_STORE.replace("ct=web-schools", f"ct={CT[subject]}")
    return text.replace(esc(B.APP_STORE), esc(store)), src.latest()


# ---------------------------------------------------------------- write

def sitemap(existing, urls):
    mine = [u for u, _ in urls]
    keep = [m.group(0) for m in re.finditer(r"  <url>.*?</url>", existing, re.S)
            if re.search(r"<loc>(.*?)</loc>", m.group(0)).group(1) not in [B.SITE + u for u in mine]]
    new = [f"  <url>\n    <loc>{B.SITE}{u}</loc>\n    <lastmod>{d}</lastmod>\n  </url>" for u, d in urls]
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(B.sitemap_order(keep + new)) + "\n</urlset>\n")


def main():
    pages, examples, facts, routes, papers = load()
    if "--verify" in sys.argv:
        own = json.loads((ROOT / "data/subject_facts.json").read_text())["facts"]
        G.verify(own)
        return
    shell = B.read_shell()
    built, urls = {}, []
    for s in ORDER:
        text, lastmod = build_page(s, pages, examples, facts, routes, papers, shell)
        built[ROOT / pages[s]["slug"] / "index.html"] = text
        urls.append((path(pages[s]), lastmod))
    site_map = sitemap((ROOT / "sitemap.xml").read_text(), urls)
    built[ROOT / "sitemap.xml"] = site_map
    if "--check" in sys.argv:
        stale = [p for p, t in built.items() if not p.exists() or p.read_text() != t]
        if stale:
            sys.exit("Out of date: " + ", ".join(str(p.relative_to(ROOT)) for p in stale))
        print("The subject pages are up to date.")
        return
    for p, t in built.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(t)
    print("Built " + ", ".join(pages[s]["slug"] for s in ORDER) + " and refreshed sitemap.xml.")


if __name__ == "__main__":
    main()
