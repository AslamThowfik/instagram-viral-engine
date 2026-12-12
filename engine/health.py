"""Daily health check. Alerts only when something needs you:
token near expiry, failed posts, stuck publishing, stalled queue, low approved queue,
duplicate captions, batch completed.
Usage: python -m engine.health"""
import os
from datetime import datetime, timedelta, timezone
from engine.common import require_instagram, load_posts, settings, now, api, ApiError, alert, publish_caption

def main():
    require_instagram()
    cfg = settings(); a = cfg["alerts"]; t = now(); rows = load_posts(); problems = []
    token = os.environ["IG_ACCESS_TOKEN"]
    try:
        dbg = api("GET", "debug_token", {"input_token": token}).get("data", {})
        if not dbg.get("is_valid", True):
            alert("Instagram token is invalid", "Publishing will fail. Create a new long-lived token and update the IG_ACCESS_TOKEN secret.")
        exp = dbg.get("expires_at") or 0
        if exp:
            left = datetime.fromtimestamp(exp, timezone.utc) - datetime.now(timezone.utc)
            print(f"token expires in {left.days} days")
            if left < timedelta(days=a["token_warn_days"]):
                alert("Instagram token expires soon", f"The token expires in {left.days} days. Update the IG_ACCESS_TOKEN secret before then.")
        else: print("token has no expiry date")
    except ApiError as e:
        alert("Instagram token check failed", str(e))
    failed = [r["post_id"] for r in rows if r["status"] == "Failed"]
    if failed: alert("Posts failed to publish", "Failed: " + ", ".join(failed))
    stuck = [r["post_id"] for r in rows if r["status"] == "Publishing"]
    if stuck: alert("Publishing is stuck", "Stuck in Publishing: " + ", ".join(stuck))
    upcoming = [r for r in rows if r["status"] == "Scheduled" and datetime.fromisoformat(r["slot_at"]) > t]
    approved_wait = [r for r in rows if r["status"] == "Approved"]
    per_day = cfg["schedule"]["posts_per_day"]
    if cfg["schedule"]["test_start"] and len(upcoming) + len(approved_wait) < a["queue_warn_days"] * per_day:
        days = (len(upcoming) + len(approved_wait)) / per_day
        alert("Approved posts running low", f"About {days:.1f} days of approved posts left. Review and merge the next batch pull request.")
    pub = sorted([r for r in rows if r["status"] == "Published" and r["published_at"]], key=lambda r: r["published_at"])
    if upcoming and pub:
        last = datetime.fromisoformat(pub[-1]["published_at"].replace("+0000", "+00:00"))
        if datetime.now(timezone.utc) - last > timedelta(hours=a["stall_hours"]):
            alert("Publishing has stopped", f"Last post was {pub[-1]['post_id']} at {pub[-1]['published_at']}, but posts are scheduled.")
    caps = {}
    for r in rows:
        c = publish_caption(r).strip()
        if c and c in caps: alert("Duplicate content detected", f"{r['post_id']} has the same caption as {caps[c]}.")
        caps.setdefault(c, r["post_id"])
    print("health check done")

if __name__ == "__main__":
    main()
