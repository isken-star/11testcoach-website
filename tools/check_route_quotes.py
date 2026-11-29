#!/usr/bin/env python3
"""Check that every quoted fact about a test is still on its source page.

Usage:
    python3 tools/check_route_quotes.py                     # every route in data/exam_routes.json
    python3 tools/check_route_quotes.py ROUTE_ID [...]      # just these routes
    python3 tools/check_route_quotes.py --file x.json       # records in another file with the same shape
                                                            # (a list of routes, e.g. new research)

A record is any {"value", "source", "quote"} object: a route field (format,
subjects, provider...) or a dated event in a cycle. The quote must appear on the
source (HTML or PDF), ignoring whitespace and curly quotes. Pages that can't be
fetched are listed separately: check those by hand in a browser.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_guide as G  # noqa: E402  (page_text, norm)

ROOT = Path(__file__).resolve().parent.parent


def records(route):
    for key, v in route.items():
        if isinstance(v, dict) and v.get("quote") and v.get("source"):
            yield key, v
    for c in route.get("cycles", []) or []:
        for e in c.get("events", []):
            if e.get("quote") and e.get("source"):
                yield f"{c['entry_year']} {e.get('label') or e['event']}", e


HEADERS = {
    # Some school sites refuse a bare client with 403; a normal browser's headers get the page.
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-GB,en;q=0.9",
}


def page_text(url):
    """The page's text, whitespace removed: HTML, PDF (pdftotext) or Word (macOS textutil)."""
    import gzip
    import html
    import subprocess
    import tempfile
    import urllib.error
    import urllib.request
    # Sites differ: some refuse the plain client, others refuse the full browser headers.
    for i, headers in enumerate((HEADERS, {"User-Agent": "Mozilla/5.0"})):
        try:
            resp = urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30)
            break
        except urllib.error.HTTPError:
            if i:
                raise
    data = resp.read()
    if resp.headers.get("Content-Encoding") == "gzip":
        data = gzip.decompress(data)
    for magic, suffix, cmd in ((b"%PDF", ".pdf", ["pdftotext", "{f}", "-"]),
                               (b"PK", ".docx", ["textutil", "-convert", "txt", "-stdout", "{f}"])):
        if data.startswith(magic):
            with tempfile.NamedTemporaryFile(suffix=suffix) as f:
                f.write(data)
                f.flush()
                out = subprocess.run([c.replace("{f}", f.name) for c in cmd], capture_output=True, text=True).stdout
            return G.norm(out)
    text = data.decode("utf-8", "replace")
    text = re.sub(r"(?s)<(script|style).*?</\1>", " ", text)
    return G.norm(html.unescape(re.sub(r"<[^>]+>", " ", text)))


def loose(text):
    """Letters and digits only: table cells and headings lose their colons and pipes when tags are stripped."""
    return re.sub(r"[^0-9a-z]", "", text.lower())


def found(quote, text):
    """'exact' if every fragment of the quote (fragments are joined with "..." in the data) is on
    the page, 'loose' if they are once punctuation is ignored, else None."""
    parts = [G.norm(p) for p in re.split(r"\.\.\.|…", quote) if len(G.norm(p)) > 3]
    if parts and all(p in text for p in parts):
        return "exact"
    lt = loose(text)
    if parts and all(loose(p) in lt for p in parts):
        return "loose"
    return None


def check(routes):
    pages, missing, unreachable, n = {}, [], [], 0
    check.loose = []
    for r in routes:
        for key, rec in records(r):
            n += 1
            url = rec["source"]
            if url not in pages:
                try:
                    pages[url] = page_text(url)
                except Exception as e:  # noqa: BLE001
                    pages[url] = None
                    print(f"  could not fetch {url}: {e}")
            if pages[url] is None:
                unreachable.append((r["route_id"] if "route_id" in r else r["id"], key, url))
            else:
                how = found(rec["quote"], pages[url])
                if not how:
                    missing.append((r.get("route_id") or r["id"], key, url, rec["quote"]))
                elif how == "loose":
                    check.loose.append((r.get("route_id") or r["id"], key))
    return n, missing, unreachable


def main():
    args = sys.argv[1:]
    if args[:1] == ["--file"]:
        routes = json.loads(Path(args[1]).read_text())
    else:
        routes = json.loads((ROOT / "data/exam_routes.json").read_text())
        if args:
            routes = [r for r in routes if r["id"] in args]
    n, missing, unreachable = check(routes)
    for rid, key, url, q in missing:
        print(f"MISS  {rid} / {key}\n      {url}\n      “{q}”")
    for rid, key, url in unreachable:
        print(f"FETCH {rid} / {key}: {url}")
    if check.loose:
        print(f"Found once punctuation is ignored ({len(check.loose)}): " + "; ".join(f"{a} / {b}" for a, b in check.loose))
    print(f"{n} quotes: {n - len(missing) - len(unreachable)} found, {len(missing)} not found, {len(unreachable)} on pages that wouldn't load.")
    if missing:
        sys.exit(1)


if __name__ == "__main__":
    main()
