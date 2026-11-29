#!/usr/bin/env python3
"""Pick one worked example per question type for the four subject pages.

Run from the website folder when the app repo sits next to it (../ElevenPlusTestCoach):
    python3 tools/pick_subject_examples.py

For every topic in each subject's bank it chooses one approved, active question
(deterministically, so a re-run gives the same examples), skipping anything the web
page can't show (charts, scenario cards, cloze gaps, reading-passage questions) and
anything already used in a free sample paper. It writes:
    data/subject_examples.json   per subject: question counts, lessons by topic, and
                                 one example question per topic
    assets/subject-examples/     the non-verbal reasoning diagrams, drawn the way the app draws them
"""
import json
import random
from pathlib import Path

import pick_samples as P

ROOT = P.ROOT
RES = P.RES
LESSONS = {"maths": "maths_lessons.json", "english": "english_lessons.json",
           "verbal_reasoning": "verbal_lessons.json", "nvr": "nvr_lessons.json"}
OUT = ROOT / "data/subject_examples.json"
PAGES = ROOT / "data/subject_pages.json"
# Explanations shorter than this rarely show the method, so they're only a fallback.
GOOD_EXPLANATION = 80
P.OUT_IMG = ROOT / "assets/subject-examples"


def active(q):
    return q.get("qualityStatus") == "approved" and q.get("isActive", True) and q.get("active", True)


def usable(q, subject):
    """pick_samples.usable, except a visualType of "none" doesn't count as a visual."""
    if q.get("visualType") == "none":
        q = {k: v for k, v in q.items() if k != "visualType"}
    return P.usable(q, subject)


def belongs(q, t):
    """Whether a question is of this question type (by skill, or by topic minus excluded skills)."""
    if t.get("skills"):
        return q.get("primarySkill") in t["skills"]
    topic = t.get("topic") or t.get("count_topic")
    return q.get("topic") == topic and q.get("primarySkill") not in t.get("exclude_skills", [])


def main():
    pages = json.loads(PAGES.read_text())["subjects"]
    used = {q["id"] for q in json.loads((ROOT / "data/sample_questions.json").read_text())}
    out = {}
    for subject, fname in P.FILES.items():
        bank = [q for q in json.loads((RES / fname).read_text()) if active(q)]
        lessons = json.loads((RES / LESSONS[subject]).read_text())
        rng = random.Random(f"subject-{subject}")
        types = {}
        for t in pages[subject]["types"]:
            mine = [q for q in bank if belongs(q, t)]
            entry = {"questions": len(mine), "example": None}
            if t.get("skills") or t.get("topic"):
                pool = [q for q in mine if usable(q, subject) and q["id"] not in used and not q.get("passageID")
                        and q.get("primarySkill") in t.get("example_skills", [q.get("primarySkill")])
                        and t.get("example_match", "") in q["questionText"]]
                tiers = [(d, True) for d in ([2], [1, 3])] + [(d, False) for d in ([2], [1, 3])]
                for diffs, long_only in tiers:
                    cands = sorted((q for q in pool if q.get("difficulty") in diffs
                                    and (not long_only or len(q["explanation"]) >= GOOD_EXPLANATION)), key=lambda q: q["id"])
                    if cands:
                        pick = rng.choice(cands)
                        used.add(pick["id"])
                        entry["example"] = P.export(pick, subject)
                        break
                if not entry["example"]:
                    raise SystemExit(f"{subject} / {t['key']}: no usable example")
            types[t["key"]] = entry
        out[subject] = {"questions": len(bank), "lessons": [les["title"] for les in lessons], "types": types}
        print(f"{subject}: {len(types)} types, {len(bank)} questions, {len(lessons)} lessons")
    # export() names image paths under /assets/samples/; these live in their own folder.
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False).replace("/assets/samples/", "/assets/subject-examples/") + "\n")


if __name__ == "__main__":
    main()
