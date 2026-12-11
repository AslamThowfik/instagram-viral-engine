"""Render posters (1080x1350 JPEG, black and white) for posts. Five templates:
A highlight statement, B big number, C question, D inverted (white), E minimal frame.
Headline words in [brackets] get the highlight box.
Usage: python -m engine.render [--all] [--sheet out.jpg] [post_id ...]"""
import re, sys
from PIL import Image, ImageDraw, ImageFont
from engine.common import ROOT, load_posts, settings

W, H, MAXW, GREY = 1080, 1350, 900, (138, 138, 138)
FONT = str(ROOT / "fonts" / "Poppins-Bold.ttf")
F = lambda s: ImageFont.truetype(FONT, s)

class Overflow(Exception): pass

def toks(t):
    out, hl = [], False
    for p in re.findall(r"\[|\]|[^\s\[\]]+", t):
        if p == "[": hl = True
        elif p == "]": hl = False
        else: out.append((p, hl))
    return out

def wrap(tk, font, d, maxw):
    lines, cur = [], []
    for w, h in tk:
        trial = cur + [(w, h)]
        if d.textlength(" ".join(x[0] for x in trial), font=font) <= maxw or not cur: cur = trial
        else: lines.append(cur); cur = [(w, h)]
    if cur: lines.append(cur)
    return lines

def fit(d, text, start, maxlines, maxw=MAXW, minsize=56):
    tk = toks(text)
    for s in range(start, minsize - 1, -4):
        f = F(s); L = wrap(tk, f, d, maxw)
        if len(L) <= maxlines and all(d.textlength(" ".join(x[0] for x in l), font=f) <= maxw for l in L):
            return s, f, L
    raise Overflow(f"headline does not fit: {text}")

def draw_lines(d, L, f, s, cy, fg, bg, boxed=True):
    lh = int(s * 1.2); top = cy - lh * len(L) / 2
    for i, l in enumerate(L):
        base = top + i * lh + s * 0.88; runs = [[l[0]]]
        for t in l[1:]:
            if t[1] == runs[-1][-1][1]: runs[-1].append(t)
            else: runs.append([t])
        sp = d.textlength(" ", font=f); ws = [d.textlength(" ".join(x[0] for x in r), font=f) for r in runs]
        x = (W - sum(ws) - sp * (len(runs) - 1)) / 2
        for r, rw in zip(runs, ws):
            txt = " ".join(z[0] for z in r)
            if r[0][1] and boxed:
                d.rectangle([x - 16, base - s * 0.70 - 22, x + rw + 16, base + 22], fill=fg)
                d.text((x, base), txt, font=f, fill=bg, anchor="ls")
            else: d.text((x, base), txt, font=f, fill=fg, anchor="ls")
            x += rw + sp

def support(d, text, y, fg, size=52):
    f = F(size); L = wrap(toks(text), f, d, MAXW)
    if len(L) > 2: raise Overflow(f"support line too long: {text}")
    for l in L:
        d.text((W / 2, y), " ".join(x[0] for x in l), font=f, fill=fg, anchor="mm"); y += 64

def render(r, path, handle):
    t = r["template"] or "A"
    bg, fg = ("white", "black") if t == "D" else ("black", "white")
    img = Image.new("RGB", (W, H), bg); d = ImageDraw.Draw(img)
    if t in ("A", "D"):
        d.text((W / 2, 172), r["label"], font=F(40), fill=GREY, anchor="mm")
        s, f, L = fit(d, r["headline"], 132, 4); draw_lines(d, L, f, s, 640, fg, bg)
        d.line([(490, 1012), (590, 1012)], fill=GREY, width=4); support(d, r["support"], 1088, fg)
    elif t == "B":
        num, rest = (r["label"].split(maxsplit=1) + [""])[:2]
        d.text((W / 2, 400), num, font=F(330), fill=fg, anchor="mm")
        d.text((W / 2, 590), rest, font=F(40), fill=GREY, anchor="mm")
        s, f, L = fit(d, r["headline"], 88, 3); draw_lines(d, L, f, s, 800, fg, bg)
        support(d, r["support"], 1088, fg)
    elif t == "C":
        d.text((90, 172), r["label"], font=F(40), fill=GREY, anchor="lm")
        s, f, L = fit(d, r["headline"], 124, 4); draw_lines(d, L, f, s, 620, fg, bg)
        d.rectangle([90, 1010, W - 90, 1150], outline=GREY, width=3); support(d, r["support"], 1080, fg, 46)
    elif t == "E":
        d.rectangle([60, 60, W - 60, H - 60], outline=GREY, width=2)
        d.text((W / 2, 190), r["label"], font=F(40), fill=GREY, anchor="mm")
        s, f, L = fit(d, r["headline"], 116, 4, maxw=860); draw_lines(d, L, f, s, 640, fg, bg, boxed=False)
        support(d, r["support"], 1060, GREY)
    else:
        raise ValueError(f"unknown template {t}")
    d.text((W / 2, 1240 if t == "E" else 1282), handle, font=F(34), fill=GREY, anchor="mm")
    img.save(path, "JPEG", quality=95, optimize=True)

def contact_sheet(paths, out):
    cols = 7; th = [Image.open(p).resize((270, 338)) for p in paths]
    rows = (len(th) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 286 + 16, rows * 354 + 16), (40, 40, 40))
    for i, im in enumerate(th): sheet.paste(im, (16 + (i % cols) * 286, 16 + (i // cols) * 354))
    sheet.save(out, "JPEG", quality=90)

def main(argv):
    sheet = None
    if "--sheet" in argv:
        i = argv.index("--sheet"); sheet = argv[i + 1]; del argv[i:i + 2]
    rows = load_posts(); handle = settings()["handle"]
    ids = set(a for a in argv if not a.startswith("--"))
    todo = [r for r in rows if ("--all" in argv or r["post_id"] in ids or (not ids and r["status"] in ("Draft", "Pending Approval", "Approved")))]
    out = []
    for r in todo:
        p = ROOT / "posters" / f"{r['post_id']}.jpg"
        render(r, p, handle); out.append(p); print("rendered", p.name)
    if sheet and out: contact_sheet(out, sheet)

if __name__ == "__main__":
    main(sys.argv[1:])
