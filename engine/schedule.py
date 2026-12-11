"""Give every Approved post a publishing slot and mark it Scheduled.
Slots rotate per config (14-day test). Posts with fixed_date get a slot on that date.
Nothing is scheduled until schedule.test_start is set.
Usage: python -m engine.schedule"""
from datetime import datetime, timedelta, date
from engine.common import ROOT, POSTS, load_posts, save_posts, settings, now, tz, git_commit

def slot_times(cfg, start, days):
    sc = cfg["schedule"]; out = []
    for i in range(days):
        day = start + timedelta(days=i)
        for idx in sc["rotation"][i % len(sc["rotation"])][: sc["posts_per_day"]]:
            h, m = map(int, sc["slots"][idx].split(":"))
            out.append(datetime(day.year, day.month, day.day, h, m, tzinfo=tz()))
    return sorted(out)

def assign(rows, cfg, current):
    start_s = cfg["schedule"]["test_start"]
    if not start_s: return 0
    start = max(date.fromisoformat(start_s), current.date())
    taken = {r["slot_at"] for r in rows if r["slot_at"]}
    free = [t for t in slot_times(cfg, date.fromisoformat(start_s), 400) if t > current and t.date() >= start and t.isoformat() not in taken]
    n = 0
    pending = sorted([r for r in rows if r["status"] == "Approved" and not r["slot_at"]], key=lambda r: (r["fixed_date"] == "", r["post_id"]))
    for r in pending:
        if r["fixed_date"]:
            opts = [t for t in free if t.date().isoformat() == r["fixed_date"]]
            if not opts:
                r["error"] = f"no free slot on fixed date {r['fixed_date']}"; continue
            t = opts[0]
        else:
            if not free: break
            t = free[0]
        free.remove(t); r["slot_at"] = t.isoformat(); r["status"] = "Scheduled"; r["error"] = ""; n += 1
    return n

if __name__ == "__main__":
    rows = load_posts(); n = assign(rows, settings(), now())
    if n:
        save_posts(rows); git_commit(f"Schedule {n} approved posts", [POSTS])
    print(f"scheduled {n}")
