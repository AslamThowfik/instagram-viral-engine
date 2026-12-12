"""Weekly report from data/metrics.csv: best and worst posts, slot ranking, what to test next.
Uses each post's latest measurement. Writes reports/YYYY-MM-DD.md and opens an issue.
Usage: python -m engine.report"""
import csv
from collections import defaultdict
from datetime import datetime
from engine.common import ROOT, load_posts, now, git_commit, alert

def num(x):
    try: return float(x)
    except (TypeError, ValueError): return 0.0

def score(m):  # saves and shares count most: they signal real value
    return num(m.get("reach")) and (num(m.get("saved")) * 3 + num(m.get("shares")) * 3 + num(m.get("comments")) * 2 + num(m.get("likes"))) / num(m.get("reach"))

def main():
    path = ROOT / "data" / "metrics.csv"
    if not path.exists(): print("no metrics yet"); return
    latest = {}
    for m in csv.DictReader(open(path, encoding="utf-8")): latest[m["post_id"]] = m
    posts = {p["post_id"]: p for p in load_posts()}
    items = [(pid, m, score(m)) for pid, m in latest.items() if pid in posts]
    if not items: print("no measured posts"); return
    items.sort(key=lambda x: x[2], reverse=True)
    by_slot, by_pillar = defaultdict(list), defaultdict(list)
    for pid, m, s in items:
        slot = datetime.fromisoformat(posts[pid]["slot_at"]).strftime("%H:%M") if posts[pid]["slot_at"] else "?"
        by_slot[slot].append(num(m.get("reach"))); by_pillar[posts[pid]["pillar"]].append(s)
    avg = lambda v: sum(v) / len(v) if v else 0
    t = now().date().isoformat()
    lines = [f"# Weekly report {t}", "", f"Posts measured: {len(items)}. Score = (3 x saves + 3 x shares + 2 x comments + likes) / reach.", "",
             "## Best posts", "| Post | Headline | Reach | Saves | Shares | Score |", "| --- | --- | --- | --- | --- | --- |"]
    for pid, m, s in items[:3]:
        lines.append(f"| {pid} | {posts[pid]['headline'].replace('[', '').replace(']', '')} | {m.get('reach')} | {m.get('saved')} | {m.get('shares')} | {s:.3f} |")
    lines += ["", "## Weakest posts", "| Post | Headline | Reach | Score |", "| --- | --- | --- | --- |"]
    for pid, m, s in items[-3:]:
        lines.append(f"| {pid} | {posts[pid]['headline'].replace('[', '').replace(']', '')} | {m.get('reach')} | {s:.3f} |")
    lines += ["", "## Average reach by slot (IST)", "| Slot | Posts | Avg reach |", "| --- | --- | --- |"]
    for slot, v in sorted(by_slot.items()): lines.append(f"| {slot} | {len(v)} | {avg(v):.0f} |")
    lines += ["", "## Average score by pillar", "| Pillar | Posts | Avg score |", "| --- | --- | --- |"]
    for p, v in sorted(by_pillar.items(), key=lambda x: -avg(x[1])): lines.append(f"| {p} | {len(v)} | {avg(v):.3f} |")
    lines += ["", "Small samples are noisy. Schedule changes are proposed for your approval, never applied automatically."]
    out = ROOT / "reports" / f"{t}.md"; out.parent.mkdir(exist_ok=True); out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    git_commit(f"Weekly report {t}", [out])
    alert(f"Weekly report ready {t}", f"See reports/{t}.md", label="report")
    print(out)

if __name__ == "__main__":
    main()
