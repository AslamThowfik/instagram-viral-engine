"""Check posts before approval: required fields, statuses, template fit, spelling,
banned characters, emojis, caption and hashtag limits, duplicates, poster files.
Usage: python -m engine.lint   (exit 1 on any error)"""
import re, sys
from PIL import Image, ImageDraw
from engine.common import ROOT, load_posts, settings, publish_caption, STATUSES
from engine import render as R

EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿\U0001F000-\U0001F2FF]")

def norm(t):
    return re.sub(r"[^a-z0-9 ]", "", t.lower().replace("[", " ").replace("]", " ")).split()

def check(rows, cfg):
    errors, warnings = [], []
    lint = cfg["lint"]; seen_ids, seen_heads = set(), {}
    try:
        from spellchecker import SpellChecker
        sp = SpellChecker(); sp.word_frequency.load_words([w.lower() for w in lint["allowed_words"]])
    except ImportError:
        sp = None; warnings.append("pyspellchecker not installed: spelling not checked")
    d = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    for r in rows:
        pid = r["post_id"] or "?"; e = lambda m: errors.append(f"{pid}: {m}")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", pid): e("bad post_id")
        if pid in seen_ids: e("duplicate post_id")
        seen_ids.add(pid)
        if r["status"] not in STATUSES: e(f"unknown status '{r['status']}'")
        for k in ("headline", "caption", "template"):
            if not r[k].strip(): e(f"missing {k}")
        cap = publish_caption(r)
        if len(cap) > lint["max_caption_chars"]: e("caption too long")
        if len(re.findall(r"#\w+", r["hashtags"])) > lint["max_hashtags"]: e("too many hashtags")
        text = " ".join([r["label"], r["headline"], r["support"], cap])
        if EMOJI.search(text): e("contains emoji")
        for c in lint["banned_chars"]:
            if c in text: e(f"contains banned character {c!r}")
        if r["headline"].count("[") != r["headline"].count("]"): e("unbalanced [ ] in headline")
        key = " ".join(norm(r["headline"]))
        if key in seen_heads: e(f"same headline as {seen_heads[key]}")
        seen_heads.setdefault(key, pid)
        try:
            if r["template"] in ("A", "D", "C", "E"): R.fit(d, r["headline"], 132, 4)
            elif r["template"] == "B": R.fit(d, r["headline"], 88, 3)
            else: e(f"unknown template {r['template']}")
            f = R.F(52)
            if len(R.wrap(R.toks(r["support"]), f, d, R.MAXW)) > 2: e("support line overflows")
        except R.Overflow as ex: e(str(ex))
        if sp:
            words = re.findall(r"[A-Za-z][A-Za-z']*", re.sub(r"#\w+", " ", text))
            bad = sp.unknown([w.lower().strip("'") for w in words if len(w) > 2])
            bad = {b for b in bad if not any(b in a.lower() for a in lint["allowed_words"])}
            if bad: e(f"possible spelling mistakes: {', '.join(sorted(bad))}")
        if r["status"] in ("Approved", "Scheduled") and not (ROOT / "posters" / f"{pid}.jpg").exists():
            e("approved but poster file missing")
    return errors, warnings

if __name__ == "__main__":
    errs, warns = check(load_posts(), settings())
    for w in warns: print("WARN", w)
    for x in errs: print("ERROR", x)
    print(f"{len(errs)} errors")
    sys.exit(1 if errs else 0)
