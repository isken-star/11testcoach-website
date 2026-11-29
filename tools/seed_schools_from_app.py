#!/usr/bin/env python3
"""One-off seed: copy the app's school catalogue into the website's data files.

Usage:
    python3 tools/seed_schools_from_app.py [path/to/app/SchoolData] [--force]

Only identifying fields come across (name, town, council, gender, school type,
test). Each one arrives UNVERIFIED (no source, no checked date), tagged
"seed": "app", because the app catalogue records sources per school, not per
fact. Nothing here is shown on a page until someone checks it against a
source and fills in "source" and "checked". Dates, places and catchment are
not in the app catalogue at all and start empty.

Refuses to overwrite existing data files without --force, so verified facts
are never clobbered by a re-run.
"""
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DEFAULT_APP = ROOT.parent / "ElevenPlusTestCoach" / "Resources" / "SchoolData"

# Councils with at least this many schools get their own hub page; the rest
# are grouped under their wider region so no hub lists only one school.
AREA_MIN_SCHOOLS = 3

GENDER = {"mixed": "co-ed", "boys": "boys", "girls": "girls"}
SCHOOL_TYPE = {
    "State grammar school": "grammar",
    "Grammar school (Northern Ireland)": "grammar",
    "Partially selective state school": "partially selective",
    "Bilateral school (selective stream)": "partially selective",
    "Integrated college with selective places (Northern Ireland)": "partially selective",
}


def slugify(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = text.lower().replace("'", "").replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def unverified(value):
    """A value carried over from the app, not yet checked against a source."""
    if value in (None, "", []):
        return empty()
    return {"value": value, "source": None, "checked": None, "seed": "app"}


def empty():
    return {"value": None, "source": None, "checked": None}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    force = "--force" in sys.argv
    app_dir = Path(args[0]) if args else DEFAULT_APP

    out_schools = DATA / "schools.json"
    out_routes = DATA / "exam_routes.json"
    if not force and (out_schools.exists() or out_routes.exists()):
        sys.exit("data/ already has school files. Re-run with --force to overwrite "
                 "(this discards every verified fact in them).")

    schools = json.loads((app_dir / "selective_schools.json").read_text())
    routes = json.loads((app_dir / "exam_routes.json").read_text())

    council_counts = Counter(s["localAuthority"] for s in schools)
    name_counts = Counter(s["name"] for s in schools)

    out = []
    seen = set()
    for s in sorted(schools, key=lambda s: (s["region"], s["localAuthority"], s["name"])):
        base = s["name"] if name_counts[s["name"]] == 1 else f'{s["name"]} {s["town"]}'
        slug = slugify(base) + "-11-plus"
        assert slug not in seen, f"duplicate slug {slug}"
        seen.add(slug)

        own_area = council_counts[s["localAuthority"]] >= AREA_MIN_SCHOOLS
        area_name = s["localAuthority"] if own_area else s["region"]
        out.append({
            "slug": slug,
            "app_id": s["id"],
            "publish": False,
            # Our own grouping for hub pages, not a fact about the school.
            "region": s["region"],
            "area": {"name": area_name, "slug": slugify(area_name)},
            "exam_route": s["examRouteID"],
            "name": unverified(s["name"]),
            "town": unverified(s["town"]),
            "local_authority": unverified(s["localAuthority"]),
            "school_type": unverified(SCHOOL_TYPE.get(s["schoolType"])),
            "gender": unverified(GENDER.get(s["genderAdmission"])),
            "year7_places": empty(),
            "eligibility": empty(),
            "official_admissions_url": unverified(s.get("officialAdmissionsURL")),
            "notes": "",
        })

    out_routes_list = []
    for r in routes:
        out_routes_list.append({
            "id": r["id"],
            "name": unverified(r["name"]),
            "provider": unverified(r["provider"]),
            # gl | cem | fsce | own | seag — picks the "how to prepare" copy.
            "exam_type": empty(),
            "format": unverified(r.get("publishedComponents")),
            "subjects": unverified(r.get("subjects")),
            "qualifying_score": empty(),
            "familiarisation_url": empty(),
            "official_url": unverified((r.get("officialSourceURLs") or [None])[0]),
            "cycles": [],
            "notes": "",
        })

    DATA.mkdir(exist_ok=True)
    out_schools.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    out_routes.write_text(json.dumps(out_routes_list, indent=2, ensure_ascii=False) + "\n")
    print(f"Wrote {len(out)} schools and {len(out_routes_list)} exam routes to data/ "
          "(every fact unverified until checked).")


if __name__ == "__main__":
    main()
