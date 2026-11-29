#!/usr/bin/env python3
"""Write 404.html (GitHub Pages serves it for any missing page), using the site shell."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_schools as B  # noqa: E402

BODY = """    <section class="page-head sch-head nf">
      <img src="/assets/taco-reading-sm.webp" alt="" aria-hidden="true" width="120" height="181">
      <div class="kicker">Page not found</div>
      <h1 class="section-title">Taco looked everywhere, but this page isn't here.</h1>
      <p class="section-sub">The link may be old, or the address may have a typo. These are the pages most parents are looking for:</p>
      <form class="hm-schools-find" action="/schools/" method="get" role="search">
        <label for="nf-q">Looking for a school? Search by school, town or council</label>
        <div class="hm-schools-row">
          <input id="nf-q" name="q" type="search" placeholder="e.g. Torbay, Reading or Tiffin" autocomplete="off" spellcheck="false">
          <button class="btn" type="submit">Find a school</button>
        </div>
      </form>
      <div class="sch-cards nf-links">
        <a class="sch-card" href="/"><b>Home</b><span>What 11+ Test Coach is and how it works</span></a>
        <a class="sch-card" href="/11-plus-sample-papers/"><b>Free sample papers</b><span>Try 11+ style questions, marked instantly</span></a>
        <a class="sch-card" href="/schools/"><b>School guides</b><span>Places, admissions figures and test dates</span></a>
        <a class="sch-card" href="/11-plus-tests/"><b>Test guides</b><span>Kent, Bucks, West Midlands, SEAG and more</span></a>
        <a class="sch-card" href="/guide/"><b>Parent guide</b><span>How to get the most from the app</span></a>
        <a class="sch-card" href="/support/"><b>Support</b><span>Questions, billing and contact</span></a>
      </div>
    </section>"""


def main():
    shell = B.read_shell()
    text = B.page(shell, title="Page not found | 11+ Test Coach",
                  description="This page doesn't exist. Find school guides, free 11+ sample papers and the app.",
                  path="/404.html", body=BODY, jsonld=[])
    text = text.replace('<link rel="canonical" href="https://11testcoach.co.uk/404.html">',
                        '<meta name="robots" content="noindex">')
    (B.ROOT / "404.html").write_text(text)
    print("Wrote 404.html")


if __name__ == "__main__":
    main()
