"""Weekly competitor research through Instagram's Business Discovery API (official).
Reads recent public posts of business/creator accounts in config competitors list and
writes content/research/YYYY-MM-DD.csv with engagement per follower and posting hour (IST).
Usage: python -m engine.research"""
import csv, os
from datetime import datetime
from engine.common import require_instagram, ROOT, settings, now, tz, api, ApiError, git_commit

FIELDS = "business_discovery.username({u}){{username,followers_count,media.limit(25){{caption,like_count,comments_count,timestamp,media_type,permalink}}}}"

def main():
    require_instagram()
    cfg = settings(); ig = os.environ["IG_USER_ID"]; rows = []
    for u in cfg.get("competitors") or []:
        try:
            bd = api("GET", ig, {"fields": FIELDS.format(u=u)})["business_discovery"]
        except (ApiError, KeyError) as e:
            print(f"skip {u}: {e}"); continue
        fol = bd.get("followers_count") or 0
        for m in bd.get("media", {}).get("data", []):
            ts = datetime.fromisoformat(m["timestamp"].replace("+0000", "+00:00")).astimezone(tz())
            eng = (m.get("like_count") or 0) + (m.get("comments_count") or 0)
            rows.append({"account": u, "followers": fol, "type": m.get("media_type"), "posted_ist": ts.strftime("%a %H:%M"),
                         "likes": m.get("like_count"), "comments": m.get("comments_count"),
                         "eng_per_1k_followers": round(eng / fol * 1000, 2) if fol else "",
                         "first_line": (m.get("caption") or "").split("\n")[0][:120], "permalink": m.get("permalink")})
    if not rows: print("no research rows (add competitors in config/settings.yml)"); return
    rows.sort(key=lambda r: -(r["eng_per_1k_followers"] or 0))
    out = ROOT / "content" / "research" / f"{now().date().isoformat()}.csv"; out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    git_commit("Weekly competitor research", [out]); print(out)

if __name__ == "__main__":
    main()
