#!/usr/bin/env python3
"""Pick questions for the free sample papers from the app's question bank.

Run from the website folder when the app repo sits next to it (../ElevenPlusTestCoach):
    python3 tools/pick_samples.py

Reads each paper's "pick" rules in data/sample_papers.json, chooses approved, active
questions (deterministically, so a re-run gives the same paper), and writes:
    data/sample_papers.json      the chosen ids filled into each section
    data/sample_questions.json   just the questions used (text, options, answer, explanation)
    data/sample_passages.json    the English passages they need
    assets/samples/*.png         non-verbal reasoning diagrams, drawn the way the app draws them

Questions that need something the web page can't show (a chart, a scenario card, a
cloze passage with gaps) are skipped.
"""
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT.parent
RES = APP / "ElevenPlusTestCoach/Resources"
sys.path.insert(0, str(APP / "Scripts"))
import render_nvr_question as R  # noqa: E402

FILES = {"maths": "maths_questions.json", "english": "english_questions.json",
         "verbal_reasoning": "verbal_reasoning_questions.json", "nvr": "non_verbal_reasoning_questions.json"}
OUT_IMG = ROOT / "assets/samples"


def usable(q, subject):
    if not (q.get("isActive", q.get("active", True)) and q.get("active", True)):
        return False
    if q.get("qualityStatus") != "approved" or len(q.get("answerOptions", [])) != 5:
        return False
    if subject == "maths" and (q.get("visual") or q.get("scenarioText") or q.get("visualType")):
        return False
    if subject == "english" and q.get("clozeGapID"):
        return False
    text = q["questionText"].lower()
    if subject != "nvr" and any(w in text for w in ("diagram", "the chart", "the graph", "shown below", "picture", "the table")):
        return False
    return True


def content_box(img, margin):
    """Bounding box of everything that isn't the app's light grey background."""
    from PIL import ImageChops, Image
    bg = Image.new("RGB", img.size, R.BG)
    box = ImageChops.difference(img.convert("RGB"), bg).convert("L").point(lambda v: 255 if v > 12 else 0).getbbox()
    if not box:
        return (0, 0, img.width, img.height)
    l, t, r, b = box
    return (max(0, l - margin), max(0, t - margin), min(img.width, r + margin), min(img.height, b + margin))


def union(boxes):
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def save_png(img, name):
    OUT_IMG.mkdir(parents=True, exist_ok=True)
    path = OUT_IMG / f"{name}.png"
    img = img.convert("P", palette=0, colors=32) if img.mode == "RGB" else img
    img.save(path, optimize=True)
    return f"/assets/samples/{name}.png", img.width, img.height


def export(q, subject):
    out = {"id": q["id"], "subject": subject, "text": q["questionText"], "answer": q["correctAnswerID"],
           "explanation": q["explanation"], "options": []}
    if q.get("passageID"):
        out["passage"] = q["passageID"]
    if subject == "nvr":
        stem = q.get("stemDiagram")
        if stem and stem.get("shapes"):
            a = R.aspect(stem)
            img = R.render_diagram(stem, 640, int(640 / a))
            img = img.crop(content_box(img, 18))
            out["stem_image"], out["stem_w"], out["stem_h"] = save_png(img, q["id"])
        # Options share one crop box, so their shapes keep the same scale as each other.
        imgs = [(o, R.render_diagram(o["diagram"], 240, int(240 / R.aspect(o["diagram"])))) for o in q["answerOptions"] if o.get("diagram")]
        if imgs:
            box = union([content_box(im, 14) for _, im in imgs])
            side = max(box[2] - box[0], box[3] - box[1])
            cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            sq = (int(cx - side / 2), int(cy - side / 2), int(cx + side / 2), int(cy + side / 2))
        for o in q["answerOptions"]:
            match = [im for oo, im in imgs if oo is o]
            if match:
                src, w, h = save_png(match[0].crop(sq), f"{q['id']}-{o['id']}")
                out["options"].append({"id": o["id"], "image": src, "w": w, "h": h})
            else:
                out["options"].append({"id": o["id"], "text": o["text"]})
    else:
        out["options"] = [{"id": o["id"], "text": o["text"]} for o in q["answerOptions"]]
    return out


def main():
    data = json.loads((ROOT / "data/sample_papers.json").read_text())
    banks = {k: json.loads((RES / f).read_text()) for k, f in FILES.items()}
    passages = {p["id"]: p for p in json.loads((RES / "english_passages.json").read_text())}
    used, chosen_all, need_passages = set(), {}, set()
    for paper in data["papers"]:
        rng = random.Random(paper["slug"])
        for sec in paper["sections"]:
            rule, subject = sec["pick"], sec["pick"]["subject"]
            pool = [q for q in banks[subject] if usable(q, subject) and q["id"] not in used]
            diffs = rule.get("difficulty", [2, 3])
            ids = []
            if rule.get("passage"):
                pid = rule["passage"]
                qs = [q for q in pool if q.get("passageID") == pid and q.get("difficulty") in diffs + [1]
                      and q["id"] not in rule.get("exclude", [])]
                rng.shuffle(qs)
                qs = sorted(qs[: rule.get("passage_questions", 5)], key=lambda q: q["id"])
                ids += [q["id"] for q in qs]
                need_passages.add(pid)
            for skill in rule.get("skills", []):
                cands = [q for q in pool if (q.get("primarySkill") == skill or q.get("topic") == skill)
                         and q.get("difficulty") in diffs and q["id"] not in ids and not q.get("passageID")]
                if not cands:
                    sys.exit(f"{paper['slug']} / {sec['title']}: no usable question for {skill}")
                ids.append(rng.choice(cands)["id"])
            sec["ids"] = ids
            used.update(ids)
            by = {q["id"]: q for q in banks[subject]}
            for i in ids:
                chosen_all[i] = export(by[i], subject)
    (ROOT / "data/sample_papers.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    (ROOT / "data/sample_questions.json").write_text(json.dumps(list(chosen_all.values()), indent=1, ensure_ascii=False) + "\n")
    ps = [{"id": p, "title": passages[p]["title"], "text": passages[p]["text"]} for p in sorted(need_passages)]
    (ROOT / "data/sample_passages.json").write_text(json.dumps(ps, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(chosen_all)} questions, {len(ps)} passages, images in {OUT_IMG}")


if __name__ == "__main__":
    main()
