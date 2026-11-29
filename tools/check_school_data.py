#!/usr/bin/env python3
"""List every school whose data is missing, unverified or stale.

Usage:
    python3 tools/check_school_data.py               # every school
    python3 tools/check_school_data.py --published   # only schools with a live page
    python3 tools/check_school_data.py --csv out.csv # also write one row per gap
    python3 tools/check_school_data.py --strict      # exit 1 if a live page relies on a stale fact

A fact counts as verified when it has a value, a source URL and a checked date.
It is stale when that checked date is more than 12 months old. Seeded values
from the app catalogue have no source yet, so they show as "unverified".
Exam-route facts (test dates, subjects...) are reported once per route, with
the schools that rely on them.
"""
import csv
import datetime as dt
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
STALE_DAYS = 365

SCHOOL_FIELDS = ["name", "town", "local_authority", "school_type", "gender",
                 "year7_places", "eligibility", "official_admissions_url"]
ROUTE_FIELDS = ["name", "provider", "exam_type", "format", "subjects",
                "qualifying_score", "familiarisation_url", "official_url"]
# Every route should have these for its latest entry year.
CYCLE_EVENTS = ["registration_opens", "registration_closes", "test", "results"]


def status(fact, today):
    if not isinstance(fact, dict) or fact.get("value") in (None, "", []):
        return "missing"
    if not fact.get("source") or not fact.get("checked"):
        return "unverified" + (" (seeded from the app)" if fact.get("seed") == "app" else "")
    age = (today - dt.date.fromisoformat(fact["checked"])).days
    if age > STALE_DAYS:
        return f"stale (checked {fact['checked']}, {age} days ago)"
    return None


def route_gaps(route, today):
    gaps = [(f, s) for f in ROUTE_FIELDS if (s := status(route.get(f), today))]
    cycles = sorted(route.get("cycles", []), key=lambda c: c["entry_year"])
    if not cycles:
        gaps.append(("dates", "missing (no entry year has any dates)"))
        return gaps
    latest = cycles[-1]
    y = latest["entry_year"]
    for ev in CYCLE_EVENTS:
        found = [e for e in latest["events"] if e.get("event") == ev]
        if not found:
            gaps.append((f"{y} {ev}", "missing"))
        for e in found:
            s = status(e, today)
            if s:
                gaps.append((f"{y} {ev}", s))
            elif not str(e["value"])[:1].isdigit():
                gaps.append((f"{y} {ev}", f"approximate only ({e['value']})"))
    for c in cycles[:-1]:
        for e in c["events"]:
            s = status(e, today)
            if s and s.startswith("stale"):
                gaps.append((f"{c['entry_year']} {e.get('event')}", s))
    if latest["entry_year"] <= today.year:
        gaps.append(("dates", f"latest entry year with dates is {y}; look for {y + 1}"))
    return gaps


def main():
    today = dt.date.today()
    published_only = "--published" in sys.argv
    strict = "--strict" in sys.argv
    csv_path = sys.argv[sys.argv.index("--csv") + 1] if "--csv" in sys.argv else None

    schools = json.loads((DATA / "schools.json").read_text())
    routes = {r["id"]: r for r in json.loads((DATA / "exam_routes.json").read_text())}
    if published_only:
        schools = [s for s in schools if s.get("publish")]

    rows = []
    complete = 0
    print(f"School data report, {today.isoformat()} (stale = checked over {STALE_DAYS} days ago)\n")
    print("SCHOOLS")
    for s in sorted(schools, key=lambda s: (s["area"]["name"], s["slug"])):
        gaps = [(f, st) for f in SCHOOL_FIELDS if (st := status(s.get(f), today))]
        # A page also needs something specific to the school beyond the basics.
        has_stats = any(status(f, today) is None for f in s.get("stats", []))
        has_events = any(status(e, today) is None for e in s.get("open_events", []))
        if not has_stats:
            gaps.append(("admissions figures", "missing"))
        if not has_events:
            gaps.append(("open events", "missing"))
        for f in s.get("stats", []) + s.get("open_events", []):
            st = status(f, today)
            if st and st.startswith("stale"):
                gaps.append((f.get("label", "fact"), st))
        live = "LIVE " if s.get("publish") else ""
        if not gaps:
            complete += 1
            continue
        name = s["name"].get("value") or s["slug"]
        print(f"  {live}{name} [{s['slug']}], {s['area']['name']}")
        for f, st in gaps:
            print(f"      {f}: {st}")
            rows.append(["school", s["slug"], name, bool(s.get("publish")), f, st])

    users = defaultdict(list)
    for s in schools:
        users[s["exam_route"]].append(s)
    route_complete = 0
    print("\nEXAM ROUTES (test facts and dates shared by the schools listed)")
    for rid in sorted(users):
        r = routes[rid]
        gaps = route_gaps(r, today)
        if not gaps:
            route_complete += 1
            continue
        live = sum(1 for s in users[rid] if s.get("publish"))
        print(f"  {r['name'].get('value') or rid} [{rid}]: {len(users[rid])} schools"
              + (f", {live} live" if live else ""))
        for f, st in gaps:
            print(f"      {f}: {st}")
            rows.append(["route", rid, r["name"].get("value") or rid, live > 0, f, st])

    print(f"\nSummary: {complete}/{len(schools)} schools have every school fact verified; "
          f"{route_complete}/{len(users)} exam routes are complete. "
          f"{len(rows)} gaps in total, {sum(1 for r in rows if r[3])} on live pages.")

    if csv_path:
        with open(csv_path, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["kind", "id", "name", "live", "field", "status"])
            w.writerows(rows)
        print(f"Wrote {csv_path}")
    # Strict mode is for CI or a pre-push check: a live page must never show a stale fact.
    if strict and any(r[3] and r[5].startswith("stale") for r in rows):
        sys.exit(1)


if __name__ == "__main__":
    main()
