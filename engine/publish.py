"""Publish the next due Scheduled post. Safe against duplicates:
1. reconcile any post left in 'Publishing' by a crashed run (never re-publish blindly)
2. create container -> wait FINISHED -> record creation_id + status Publishing -> commit
3. media_publish -> verify media exists -> status Published -> commit
Usage: python -m engine.publish"""
import os, sys, time
from datetime import datetime, timedelta
from engine.common import (require_instagram, ROOT, POSTS, load_posts, save_posts, settings, now, api, ApiError,
                           publish_caption, git_commit, alert)

def image_url(r):
    base = os.environ.get("IMAGE_BASE") or f"https://raw.githubusercontent.com/{os.environ.get('GITHUB_REPOSITORY', '')}/main"
    return f"{base}/posters/{r['post_id']}.jpg"

def reconcile(rows, ig):
    """A post stuck in Publishing: look for it among recent media by caption."""
    changed = False
    for r in [x for x in rows if x["status"] == "Publishing"]:
        recent = api("GET", f"{ig}/media", {"fields": "id,caption,permalink,timestamp", "limit": 25}).get("data", [])
        cap = publish_caption(r).strip()
        hit = next((m for m in recent if (m.get("caption") or "").strip() == cap), None)
        if hit:
            r.update(status="Published", media_id=hit["id"], permalink=hit.get("permalink", ""), published_at=hit.get("timestamp", ""), error="")
            print(f"reconciled {r['post_id']} as published ({hit['id']})")
        else:
            r.update(status="Failed", error="interrupted during publishing; not found on Instagram")
            alert(f"Post {r['post_id']} needs review", "A run stopped while publishing this post and it was not found on Instagram. It was NOT retried, to avoid a duplicate. Re-approve it to try again.")
        changed = True
    return changed

def due(rows, cfg, current):
    late = timedelta(minutes=cfg["schedule"]["max_late_minutes"])
    out = []
    for r in rows:
        if r["status"] != "Scheduled" or not r["slot_at"]: continue
        t = datetime.fromisoformat(r["slot_at"])
        if t <= current:
            if current - t > late:
                r.update(status="Failed", error=f"missed slot {r['slot_at']} by more than {late}")
                alert(f"Post {r['post_id']} missed its slot", f"Slot {r['slot_at']} passed without publishing. It was not posted late. Re-approve it to reschedule.")
            else: out.append(r)
    return sorted(out, key=lambda r: r["slot_at"])

def publish_one(r, ig, cfg):
    if cfg["publishing"]["dry_run"]:
        print(f"DRY RUN would publish {r['post_id']} with {image_url(r)}"); return
    try:
        c = api("POST", f"{ig}/media", {"image_url": image_url(r), "caption": publish_caption(r)})
        cid = c["id"]
        for _ in range(30):
            st = api("GET", cid, {"fields": "status_code"}).get("status_code")
            if st == "FINISHED": break
            if st in ("ERROR", "EXPIRED"): raise RuntimeError(f"container status {st}")
            time.sleep(int(os.environ.get("ENGINE_POLL_SECONDS", "5")))
        else: raise RuntimeError("container processing timed out")
    except (ApiError, RuntimeError, KeyError) as e:
        r["attempts"] = str(int(r["attempts"] or 0) + 1); r["error"] = str(e)[:300]
        if int(r["attempts"]) >= cfg["publishing"]["max_attempts"]:
            r["status"] = "Failed"
            alert(f"Post {r['post_id']} failed to publish", f"Error after {r['attempts']} attempts: {e}")
        return
    # Reserve before the irreversible call.
    r.update(status="Publishing", creation_id=cid, error="")
    save_posts(ROWS); git_commit(f"Reserve {r['post_id']}", [POSTS])
    try:
        res = api("POST", f"{ig}/media_publish", {"creation_id": cid})
        m = api("GET", res["id"], {"fields": "id,permalink,timestamp"})
    except ApiError as e:
        # Leave as Publishing: next run reconciles against Instagram instead of re-posting.
        r["error"] = str(e)[:300]; save_posts(ROWS); git_commit(f"Publish error {r['post_id']}", [POSTS])
        raise
    r.update(status="Published", media_id=m["id"], permalink=m.get("permalink", ""), published_at=m.get("timestamp", ""))
    print(f"published {r['post_id']} -> {r['permalink']}")

ROWS = []

def main():
    global ROWS
    require_instagram()
    cfg = settings(); ig = os.environ["IG_USER_ID"]
    ROWS = load_posts()
    changed = reconcile(ROWS, ig)
    todo = due(ROWS, cfg, now())
    changed = changed or any(r["status"] == "Failed" for r in ROWS)
    for r in todo[: cfg["publishing"]["max_publishes_per_run"]]:
        publish_one(r, ig, cfg); changed = True
    save_posts(ROWS); git_commit("Update publishing status", [POSTS])
    print(f"due {len(todo)}")

if __name__ == "__main__":
    main()
