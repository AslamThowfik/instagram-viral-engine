"""Shared helpers: settings, the posts database, time, Graph API, git and alerts."""
import csv, json, os, subprocess, time, urllib.parse, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
POSTS = Path(os.environ.get("ENGINE_POSTS") or ROOT / "content" / "posts.csv")
FIELDS = ["post_id", "status", "slot_at", "fixed_date", "template", "label", "headline", "support",
          "caption", "cta", "hashtags", "keywords", "song", "artist", "pillar", "occasion", "emotion",
          "image", "creation_id", "media_id", "permalink", "published_at", "attempts", "error"]
STATUSES = ["Draft", "Pending Approval", "Approved", "Scheduled", "Publishing", "Published", "Failed", "Rejected"]

def settings():
    return yaml.safe_load((ROOT / "config" / "settings.yml").read_text(encoding="utf-8"))

def tz():
    s = settings()["timezone_offset"]; sign = -1 if s[0] == "-" else 1
    h, m = s[1:].split(":")
    return timezone(sign * timedelta(hours=int(h), minutes=int(m)))

def now():
    fake = os.environ.get("ENGINE_NOW")  # for tests
    return datetime.fromisoformat(fake) if fake else datetime.now(tz())

def load_posts(path=POSTS):
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k in FIELDS: r.setdefault(k, "")
    return rows

def save_posts(rows, path=POSTS):
    tmp = Path(path).with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
    tmp.replace(path)

def publish_caption(r):
    parts = [r["caption"].strip(), r["cta"].strip(), r["hashtags"].strip()]
    return "\n\n".join(p for p in parts if p)

def require_instagram():
    """Exit quietly (success) until the Instagram secrets are added, so an unconfigured
    repo does not produce failed runs every 30 minutes."""
    if not os.environ.get("IG_ACCESS_TOKEN") or not os.environ.get("IG_USER_ID"):
        print("Instagram secrets not set yet (IG_ACCESS_TOKEN, IG_USER_ID). Nothing to do.")
        raise SystemExit(0)
    # Secrets pasted with a trailing space/newline break the Authorization header.
    os.environ["IG_ACCESS_TOKEN"] = os.environ["IG_ACCESS_TOKEN"].strip()
    os.environ["IG_USER_ID"] = os.environ["IG_USER_ID"].strip()
    if instagram_login_token() and not os.environ.get("GRAPH_BASE"):
        # Tokens from "API setup with Instagram login" (IGAA...) only work on graph.instagram.com,
        # and address the account by its Instagram-login user_id.
        os.environ["GRAPH_BASE"] = settings().get("instagram_login_api_base", "https://graph.instagram.com/v26.0")
        uid = api("GET", "me", {"fields": "user_id,username"}).get("user_id")
        if uid: os.environ["IG_USER_ID"] = str(uid)

def instagram_login_token():
    return os.environ.get("IG_ACCESS_TOKEN", "").strip().startswith("IG")

# ---------- Graph API ----------
class ApiError(Exception):
    def __init__(self, status, body):
        self.status, self.body = status, body
        err = body.get("error", {}) if isinstance(body, dict) else {}
        super().__init__(f"HTTP {status}: {err.get('message', body)} (code {err.get('code')}, subcode {err.get('error_subcode')})")

def api(method, path, params=None, base=None):
    base = base or os.environ.get("GRAPH_BASE") or settings()["api_base"]
    token = os.environ["IG_ACCESS_TOKEN"]
    params = dict(params or {})
    url = f"{base}/{path.lstrip('/')}"
    data = None
    if method == "GET":
        if params: url += "?" + urllib.parse.urlencode(params)
    else:
        data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(url, data=data, method=method, headers={"Authorization": f"Bearer {token}"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            try: body = json.loads(e.read())
            except Exception: body = {"error": {"message": "non-JSON error"}}
            if e.code >= 500 and attempt < 2: time.sleep(5 * (attempt + 1)); continue
            raise ApiError(e.code, body)
        except urllib.error.URLError:
            if attempt < 2: time.sleep(5 * (attempt + 1)); continue
            raise

# ---------- git ----------
def git_commit(message, paths):
    if os.environ.get("ENGINE_NO_GIT"): return
    subprocess.run(["git", "add", *map(str, paths)], check=True, cwd=ROOT)
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT).returncode == 0: return
    subprocess.run(["git", "-c", "user.name=Instagram Engine", "-c", "user.email=engine@users.noreply.github.com",
                    "commit", "-m", message], check=True, cwd=ROOT)
    for attempt in range(3):
        if subprocess.run(["git", "push", "origin", "HEAD:main"], cwd=ROOT).returncode == 0: return
        subprocess.run(["git", "pull", "--rebase", "origin", "main"], check=True, cwd=ROOT)
    raise SystemExit("git push failed")

# ---------- alerts (GitHub issues, deduplicated by title) ----------
def alert(title, body, label="alert"):
    print(f"ALERT: {title}\n{body}")
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    if not repo or not token or os.environ.get("ENGINE_NO_ALERTS"): return
    h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    q = urllib.parse.urlencode({"state": "open", "labels": label, "per_page": 100})
    with urllib.request.urlopen(urllib.request.Request(f"https://api.github.com/repos/{repo}/issues?{q}", headers=h), timeout=30) as r:
        if any(i["title"] == title for i in json.load(r)): return
    data = json.dumps({"title": title, "body": body, "labels": [label]}).encode()
    urllib.request.urlopen(urllib.request.Request(f"https://api.github.com/repos/{repo}/issues", data=data, headers=h, method="POST"), timeout=30)
