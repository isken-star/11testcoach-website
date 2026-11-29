#!/usr/bin/env python3
"""Build the free sample papers from data/sample_papers.json + data/sample_questions.json.

Usage:
    python3 tools/build_samples.py           # write 11-plus-sample-papers/ and refresh sitemap.xml
    python3 tools/build_samples.py --check   # exit 1 if the committed pages are out of date

    /11-plus-sample-papers/          hub: every paper, how to use them
    /11-plus-sample-papers/<slug>/   one paper: questions to answer on screen, marked
                                     instantly, plus a printable version with the answers

The questions are copied from the app's bank by tools/pick_samples.py (run from the
app repo), so this script needs nothing outside the website folder. Each paper is
our own questions written in the style of a test; nothing is copied from official
or commercial papers, and every page says so.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_schools as B  # noqa: E402  (shared page shell, header, footer, helpers)

ROOT = B.ROOT
DIR = "11-plus-sample-papers"
APP_STORE = B.APP_STORE.replace("ct=web-schools", "ct=web-samples")
esc = B.esc
sitemap_order = B.sitemap_order
LETTERS = "ABCDE"


def load():
    papers = json.loads((ROOT / "data/sample_papers.json").read_text())
    bank = {q["id"]: q for q in json.loads((ROOT / "data/sample_questions.json").read_text())}
    passages = {p["id"]: p for p in json.loads((ROOT / "data/sample_passages.json").read_text())}
    return papers, bank, passages


def paras(text):
    return "".join(f"<p>{esc(p.strip())}</p>" for p in re.split(r"\n\s*\n", text) if p.strip())


def cta_block(heading, line):
    return B.cta_block(heading, line).replace(esc(B.APP_STORE), esc(APP_STORE))


def option_html(q, n, o, i):
    name = f"q{n}"
    if o.get("image"):
        body = f'<img src="{o["image"]}" alt="Option {LETTERS[i]}" width="{o["w"]}" height="{o["h"]}" loading="lazy">'
    else:
        body = f"<span>{esc(o['text'])}</span>"
    return (f'<label class="sp-opt"><input type="radio" name="{name}" value="{o["id"]}">'
            f'<b>{LETTERS[i]}</b>{body}</label>')


def question_html(q, n):
    stem = ""
    if q.get("stem_image"):
        stem = (f'<img class="sp-stem" src="{q["stem_image"]}" alt="{esc(q.get("alt") or "The question diagram")}" '
                f'width="{q["stem_w"]}" height="{q["stem_h"]}" loading="lazy">')
    right = LETTERS[[o["id"] for o in q["options"]].index(q["answer"])]
    grid = " sp-opts-img" if any(o.get("image") for o in q["options"]) else ""
    return (f'      <fieldset class="sp-q" data-answer="{q["answer"]}" id="q{n}">\n'
            f'        <legend><span class="sp-n">{n}</span> {esc(q["text"])}</legend>\n'
            f'        {stem}\n'
            f'        <div class="sp-opts{grid}">' + "".join(option_html(q, n, o, i) for i, o in enumerate(q["options"])) + '</div>\n'
            f'        <p class="sp-explain" hidden><b>Answer: {right}.</b> {esc(q["explanation"])}</p>\n'
            f'      </fieldset>')


def answer_key(paper, bank):
    rows, n = [], 0
    for sec in paper["sections"]:
        rows.append(f'<h3>{esc(sec["title"])}</h3><ol start="{n + 1}">')
        for qid in sec["ids"]:
            n += 1
            q = bank[qid]
            right = LETTERS[[o["id"] for o in q["options"]].index(q["answer"])]
            rows.append(f"<li><b>{right}</b> {esc(q['explanation'])}</li>")
        rows.append("</ol>")
    return "".join(rows)


SAMPLE_JS = """<script>
  (function () {
    var form = document.getElementById('sp-paper');
    if (!form) return;
    var result = document.getElementById('sp-result');
    // Optional timer: counts down the suggested time, never stops the paper.
    var tBtn = document.getElementById('sp-timer'), tOut = document.getElementById('sp-time'), left = +tBtn.dataset.seconds, tick;
    function show() { var m = Math.floor(Math.abs(left) / 60), s = Math.abs(left) % 60; tOut.textContent = (left < 0 ? 'Over by ' : '') + m + ':' + (s < 10 ? '0' : '') + s; }
    tBtn.addEventListener('click', function () {
      if (tick) { clearInterval(tick); tick = null; tBtn.textContent = 'Resume timer'; return; }
      tBtn.textContent = 'Pause timer'; show();
      tick = setInterval(function () { left--; show(); }, 1000);
    });
    document.getElementById('sp-print').addEventListener('click', function () { window.print(); });
    // The printed copy ends with the answer key on its own page.
    var key = document.querySelector('.sp-key details'), wasOpen;
    window.addEventListener('beforeprint', function () { wasOpen = key.open; key.open = true; });
    window.addEventListener('afterprint', function () { key.open = wasOpen; });
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      if (tick) { clearInterval(tick); tick = null; tBtn.textContent = 'Resume timer'; }
      var qs = form.querySelectorAll('.sp-q'), right = 0, per = {};
      qs.forEach(function (q) {
        var pick = q.querySelector('input:checked'), ok = pick && pick.value === q.dataset.answer;
        var sec = q.closest('.sp-sec').dataset.title;
        per[sec] = per[sec] || [0, 0]; per[sec][1]++;
        if (ok) { right++; per[sec][0]++; }
        q.classList.remove('is-right', 'is-wrong', 'is-blank');
        q.classList.add(ok ? 'is-right' : pick ? 'is-wrong' : 'is-blank');
        q.querySelector('.sp-explain').hidden = false;
        q.querySelectorAll('.sp-opt').forEach(function (l) {
          l.classList.toggle('is-answer', l.querySelector('input').value === q.dataset.answer);
        });
      });
      var lines = Object.keys(per).map(function (k) { return '<li>' + k + ': <b>' + per[k][0] + ' / ' + per[k][1] + '</b></li>'; }).join('');
      result.querySelector('.sp-score').textContent = right + ' out of ' + qs.length;
      result.querySelector('ul').innerHTML = lines;
      result.hidden = false;
      result.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  })();
</script>"""


def build_paper(paper, bank, passages, papers, shell):
    path = f"/{DIR}/{paper['slug']}/"
    trail = [("Home", "/"), ("Free sample papers", f"/{DIR}/"), (paper["short"], path)]
    crumb_html, crumb_ld = B.crumbs(trail)
    total_q = sum(len(s["ids"]) for s in paper["sections"])
    minutes = sum(s["minutes"] for s in paper["sections"])
    out = [f"    {crumb_html}",
           f"""    <section class="page-head sch-head">
      <div class="kicker">Free 11+ sample paper</div>
      <h1 class="section-title">{esc(paper['h1'])}</h1>
      <p class="section-sub">{esc(paper['lead'])}</p>
      <ul class="sch-chips"><li>{total_q} questions</li><li>About {minutes} minutes</li><li>{esc(paper['subjects'])}</li><li>Answers and explanations</li><li>No sign-up</li></ul>
    </section>"""]
    about = "".join(f"<p>{x}</p>" for x in paper["about"])
    tips = "".join(f"<li>{x}</li>" for x in paper["tips"])
    out.append(f"""    <section class="sch-sec">
      <h2>About this paper</h2>
      {about}
      <ul class="sch-list">{tips}</ul>
      <p class="sch-note">These are our own questions, written in the style of the test. They are not official or past papers, and no exam board has checked them.</p>
    </section>""")
    out.append(f"""    <div class="sp-bar">
      <button type="button" class="btn ghost" id="sp-timer" data-seconds="{minutes * 60}">Start {minutes}-min timer</button>
      <span id="sp-time" aria-live="off"></span>
      <button type="button" class="btn ghost" id="sp-print">Print</button>
    </div>""")
    body, n = [], 0
    for sec in paper["sections"]:
        body.append(f'    <section class="sp-sec" data-title="{esc(sec["title"])}">\n'
                    f'      <h2>{esc(sec["title"])} <span class="sch-n">{len(sec["ids"])} questions · about {sec["minutes"]} minutes</span></h2>\n'
                    f'      <p class="sp-howto">{esc(sec["howto"])}</p>')
        shown = set()
        for qid in sec["ids"]:
            q = bank[qid]
            pid = q.get("passage")
            if pid and pid not in shown:
                shown.add(pid)
                p = passages[pid]
                body.append(f'      <div class="sp-passage"><h3>{esc(p["title"])}</h3>{paras(p["text"])}</div>')
            n += 1
            body.append(question_html(q, n))
        body.append("    </section>")
    out.append('    <form id="sp-paper" class="sp-paper">\n' + "\n".join(body) + """
      <div class="sp-submit"><button class="btn" type="submit">Mark my answers</button></div>
    </form>""")
    out.append(f"""    <section class="sp-result" id="sp-result" hidden>
      <h2>Your score: <span class="sp-score"></span></h2>
      <ul></ul>
      <p>Each question now shows the right answer and why. {esc(paper['after'])}</p>
      <a class="store-badge" href="{esc(APP_STORE)}"><img src="/assets/app-store-badge.svg" alt="Download on the App Store" width="156" height="52"></a>
    </section>""")
    out.append(f"""    <section class="sch-sec sp-key" id="answers">
      <details>
        <summary>Answers and explanations</summary>
        {answer_key(paper, bank)}
      </details>
    </section>""")
    if paper.get("test_links"):
        links = " · ".join(f'<a href="{u}">{esc(t)}</a>' for t, u in paper["test_links"])
        out.append(f'    <section class="sch-sec">\n      <h2>The real test</h2>\n      <p>{esc(paper["test_line"])}</p>\n      <p class="sch-links">{links}</p>\n    </section>')
    others = [p for p in papers if p["slug"] != paper["slug"]]
    if others:
        out.append('    <section class="sch-sec">\n      <h2>More free sample papers</h2>\n      <div class="sch-cards">'
                   + "".join(paper_card(p) for p in others) + "</div>\n    </section>")
    out.append(cta_block("Thousands more questions like these, with Taco",
                         "Short lessons that teach each topic, then exam-style practice and timed mocks in "
                         "maths, English, verbal and non-verbal reasoning. <b>7-day free trial.</b>"))
    jsonld = [{"@context": "https://schema.org", "@type": "LearningResource", "name": paper["title"],
               "url": B.SITE + path, "description": paper["description"], "inLanguage": "en-GB",
               "learningResourceType": "Practice test", "educationalLevel": "Year 5 to Year 6 (ages 9 to 11)",
               "isAccessibleForFree": True, "timeRequired": f"PT{minutes}M",
               "teaches": paper["subjects"], "provider": {"@type": "Organization", "name": "11+ Test Coach", "url": B.SITE}},
              crumb_ld]
    html_text = B.page(shell, title=paper["title"], description=paper["description"], path=path,
                       body="\n\n".join(out) + "\n" + SAMPLE_JS, jsonld=jsonld)
    return html_text.replace(esc(B.APP_STORE), esc(APP_STORE))


def paper_card(p):
    total_q = sum(len(s["ids"]) for s in p["sections"])
    minutes = sum(s["minutes"] for s in p["sections"])
    return (f'<a class="sch-card" href="/{DIR}/{p["slug"]}/"><b>{esc(p["short"])}</b>'
            f'<span>{esc(p["subjects"])} · {total_q} questions · about {minutes} min</span></a>')


def build_hub(hub, papers, shell):
    crumb_html, crumb_ld = B.crumbs([("Home", "/"), ("Free sample papers", f"/{DIR}/")])
    out = [f"    {crumb_html}",
           f"""    <section class="page-head sch-head">
      <div class="kicker">Free 11+ practice</div>
      <h1 class="section-title">{esc(hub['h1'])}</h1>
      <p class="section-sub">{esc(hub['lead'])}</p>
    </section>""",
           '    <section class="sch-sec">\n      <h2>Choose a paper</h2>\n      <div class="sch-cards sp-cards">'
           + "".join(paper_card(p) for p in papers) + "</div>\n    </section>"]
    for h, body in hub["sections"]:
        out.append(f'    <section class="sch-sec">\n      <h2>{esc(h)}</h2>\n      {body}\n    </section>')
    faq = [tuple(x) for x in hub["faq"]]
    out.append(B.faq_section(faq))
    out.append(cta_block("Thousands more questions, with Taco",
                         "Short lessons that teach each topic, then exam-style practice and timed mocks in "
                         "maths, English, verbal and non-verbal reasoning. <b>7-day free trial.</b>"))
    jsonld = [{"@context": "https://schema.org", "@type": "CollectionPage", "name": hub["title"],
               "url": f"{B.SITE}/{DIR}/", "description": hub["description"], "inLanguage": "en-GB",
               "hasPart": [{"@type": "LearningResource", "name": p["title"], "url": f"{B.SITE}/{DIR}/{p['slug']}/"} for p in papers]},
              crumb_ld]
    text = B.page(shell, title=hub["title"], description=hub["description"], path=f"/{DIR}/",
                  body="\n\n".join(x for x in out if x), jsonld=jsonld)
    return text.replace(esc(B.APP_STORE), esc(APP_STORE))


def sitemap(existing, urls):
    keep = [m.group(0) for m in re.finditer(r"  <url>.*?</url>", existing, re.S) if f"/{DIR}/" not in m.group(0)]
    new = [f"  <url>\n    <loc>{B.SITE}{p}</loc>\n    <lastmod>{d}</lastmod>\n  </url>" for p, d in urls]
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(sitemap_order(keep + new)) + "\n</urlset>\n")


def build():
    data, bank, passages = load()
    shell = B.read_shell()
    papers = data["papers"]
    files = {f"{DIR}/index.html": build_hub(data["hub"], papers, shell)}
    urls = [(f"/{DIR}/", data["updated"])]
    for p in papers:
        files[f"{DIR}/{p['slug']}/index.html"] = build_paper(p, bank, passages, papers, shell)
        urls.append((f"/{DIR}/{p['slug']}/", data["updated"]))
    return files, sitemap((ROOT / "sitemap.xml").read_text(), urls)


def main():
    files, site_map = build()
    if "--check" in sys.argv:
        stale = [f for f, t in files.items() if not (ROOT / f).exists() or (ROOT / f).read_text() != t]
        if (ROOT / "sitemap.xml").read_text() != site_map:
            stale.append("sitemap.xml")
        if stale:
            sys.exit("Out of date: " + ", ".join(stale))
        print("Sample papers are up to date.")
        return
    for f, t in files.items():
        (ROOT / f).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / f).write_text(t)
    (ROOT / "sitemap.xml").write_text(site_map)
    print(f"Built {len(files)} sample paper pages and refreshed sitemap.xml.")


if __name__ == "__main__":
    main()
