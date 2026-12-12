"""Daily: pull per-post metrics and account totals into data/metrics.csv and data/account.csv.
Usage: python -m engine.insights"""
import csv, os
from datetime import datetime
from engine.common import require_instagram, ROOT, load_posts, now, api, ApiError, git_commit

METRICS = ["reach", "saved", "shares", "likes", "comments", "total_interactions", "views", "profile_visits", "follows"]
MFILE, AFILE = ROOT / "data" / "metrics.csv", ROOT / "data" / "account.csv"

def post_metrics(media_id):
    out = {}
    try:
        res = api("GET", f"{media_id}/insights", {"metric": ",".join(METRICS)})
    except ApiError:
        # Some metrics are not available for every post; fall back one by one.
        res = {"data": []}
        for m in METRICS:
            try: res["data"] += api("GET", f"{media_id}/insights", {"metric": m}).get("data", [])
            except ApiError: pass
    for d in res.get("data", []):
        v = d.get("values", [{}])[0].get("value", d.get("total_value", {}).get("value", ""))
        out[d["name"]] = v
    return out

def append(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with open(path, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        if new: w.writeheader()
        w.writerows(rows)

def main():
    require_instagram()
    ig = os.environ["IG_USER_ID"]; t = now()
    acct = api("GET", ig, {"fields": "username,followers_count,media_count"})
    append(AFILE, ["date", "username", "followers", "media_count"],
           [{"date": t.date().isoformat(), "username": acct.get("username"), "followers": acct.get("followers_count"), "media_count": acct.get("media_count")}])
    rows = []
    for p in load_posts():
        if p["status"] != "Published" or not p["media_id"]: continue
        age_h = (t - datetime.fromisoformat(p["slot_at"])).total_seconds() / 3600 if p["slot_at"] else ""
        rows.append({"date": t.date().isoformat(), "post_id": p["post_id"], "slot_at": p["slot_at"], "age_hours": round(age_h, 1) if age_h != "" else "",
                     **{m: "" for m in METRICS}, **post_metrics(p["media_id"])})
    if rows: append(MFILE, ["date", "post_id", "slot_at", "age_hours", *METRICS], rows)
    git_commit("Daily insights", [AFILE] + ([MFILE] if rows else []))
    print(f"followers {acct.get('followers_count')}, {len(rows)} posts measured")

if __name__ == "__main__":
    main()
