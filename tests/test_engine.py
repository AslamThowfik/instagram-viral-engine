"""End-to-end tests against a fake Instagram Graph API. No network, no git, no alerts."""
import json, os, sys, tempfile, threading, unittest, shutil
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

TMP = tempfile.mkdtemp()
os.environ.update(ENGINE_POSTS=os.path.join(TMP, "posts.csv"), ENGINE_NO_GIT="1", ENGINE_NO_ALERTS="1",
                  IG_ACCESS_TOKEN="test-token", IG_USER_ID="17840000", ENGINE_POLL_SECONDS="0",
                  IMAGE_BASE="https://example.test/repo")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine import common, schedule, publish, lint  # noqa: E402

class Fake(BaseHTTPRequestHandler):
    state = {}
    def log_message(self, *a): pass
    def reply(self, code, obj):
        b = json.dumps(obj).encode(); self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        p = urlparse(self.path); path = p.path.strip("/")
        S = Fake.state
        if path.endswith("/media"): return self.reply(200, {"data": S["media"]})
        if path.startswith("c"): return self.reply(200, {"status_code": "FINISHED"})
        m = next((m for m in S["media"] if m["id"] == path), None)
        if m: return self.reply(200, m)
        return self.reply(404, {"error": {"message": "not found", "code": 100}})
    def do_POST(self):
        p = urlparse(self.path); path = p.path.strip("/"); body = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        S = Fake.state
        if path.endswith("/media"):
            if S.get("fail_container"): return self.reply(400, {"error": {"message": "bad image", "code": 9004}})
            cid = f"c{len(S['containers']) + 1}"; S["containers"][cid] = body["caption"][0]
            return self.reply(200, {"id": cid})
        if path.endswith("/media_publish"):
            cid = body["creation_id"][0]
            mid = f"m{len(S['media']) + 1}"
            S["media"].append({"id": mid, "caption": S["containers"][cid], "permalink": f"https://instagram.test/p/{mid}", "timestamp": "2026-12-20T03:00:00+0000"})
            S["publishes"] += 1
            return self.reply(200, {"id": mid})
        return self.reply(404, {"error": {"message": "nope"}})

def make_rows(n=4, status="Approved"):
    rows = []
    for i in range(1, n + 1):
        rows.append({k: "" for k in common.FIELDS} | {"post_id": f"T{i:02d}", "status": status, "template": "A",
                     "label": "TEST.", "headline": f"POST NUMBER {i} [NOW.]", "support": "Do it today.",
                     "caption": f"Caption number {i}.", "cta": "Save this.", "hashtags": "#1PercentDaily", "attempts": "0"})
    return rows

class EngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), Fake); threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        os.environ["GRAPH_BASE"] = f"http://127.0.0.1:{cls.srv.server_port}"
    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); shutil.rmtree(TMP, ignore_errors=True)
    def setUp(self):
        Fake.state = {"media": [], "containers": {}, "publishes": 0}
        self.cfg = common.settings(); self.cfg["schedule"]["test_start"] = "2026-12-20"; self.cfg["publishing"]["dry_run"] = False
        publish.settings = schedule.settings = lambda: self.cfg

    def run_at(self, iso):
        os.environ["ENGINE_NOW"] = iso; publish.main(); return common.load_posts()

    def test_schedule_rotation_balances_slots(self):
        self.cfg["schedule"].update(posts_per_day=2, slots=["08:00", "12:30", "18:30", "21:30"], rotation=[[0, 2], [1, 3], [0, 3], [1, 2]])
        rows = make_rows(28); schedule.assign(rows, self.cfg, common.now().replace(year=2026, month=12, day=19))
        from collections import Counter
        c = Counter(r["slot_at"][11:16] for r in rows)
        self.assertEqual(c, Counter({"08:00": 7, "12:30": 7, "18:30": 7, "21:30": 7}))
        self.assertTrue(all(r["status"] == "Scheduled" for r in rows))

    def test_nothing_scheduled_without_start_date(self):
        self.cfg["schedule"]["test_start"] = ""; rows = make_rows(2)
        self.assertEqual(schedule.assign(rows, self.cfg, common.now()), 0)

    def test_publish_once_and_never_twice(self):
        rows = make_rows(2); schedule.assign(rows, self.cfg, common.now().replace(year=2026, month=12, day=19)); common.save_posts(rows)
        first = rows[0]["slot_at"]
        r = self.run_at(first.replace("08:00:00", "08:10:00"))
        self.assertEqual(r[0]["status"], "Published"); self.assertTrue(r[0]["media_id"])
        self.assertEqual(Fake.state["publishes"], 1)
        r = self.run_at(first.replace("08:00:00", "08:40:00"))  # next run, same window
        self.assertEqual(Fake.state["publishes"], 1)
        self.assertEqual(r[1]["status"], "Scheduled")  # second post's slot not due yet

    def test_unapproved_posts_never_publish(self):
        rows = make_rows(2, status="Pending Approval"); rows[0]["slot_at"] = "2026-12-20T08:00:00+05:30"; common.save_posts(rows)
        self.run_at("2026-12-20T08:05:00+05:30"); self.assertEqual(Fake.state["publishes"], 0)

    def test_crash_after_reserve_is_reconciled_not_reposted(self):
        rows = make_rows(1); rows[0].update(status="Publishing", slot_at="2026-12-20T08:00:00+05:30")
        common.save_posts(rows)
        Fake.state["media"].append({"id": "m9", "caption": common.publish_caption(rows[0]), "permalink": "https://instagram.test/p/m9", "timestamp": "x"})
        r = self.run_at("2026-12-20T09:00:00+05:30")
        self.assertEqual(r[0]["status"], "Published"); self.assertEqual(r[0]["media_id"], "m9"); self.assertEqual(Fake.state["publishes"], 0)

    def test_crash_not_on_instagram_marks_failed_without_retry(self):
        rows = make_rows(1); rows[0].update(status="Publishing", slot_at="2026-12-20T08:00:00+05:30"); common.save_posts(rows)
        r = self.run_at("2026-12-20T09:00:00+05:30")
        self.assertEqual(r[0]["status"], "Failed"); self.assertEqual(Fake.state["publishes"], 0)

    def test_container_error_retries_then_fails(self):
        Fake.state["fail_container"] = True
        rows = make_rows(1); rows[0].update(status="Scheduled", slot_at="2026-12-20T08:00:00+05:30"); common.save_posts(rows)
        for minute in ("05", "35"):
            r = self.run_at(f"2026-12-20T08:{minute}:00+05:30"); self.assertEqual(r[0]["status"], "Scheduled")
        r = self.run_at("2026-12-20T09:05:00+05:30")
        self.assertEqual(r[0]["status"], "Failed"); self.assertEqual(r[0]["attempts"], "3")

    def test_missed_slot_is_not_posted_late(self):
        rows = make_rows(1); rows[0].update(status="Scheduled", slot_at="2026-12-20T08:00:00+05:30"); common.save_posts(rows)
        r = self.run_at("2026-12-20T13:00:00+05:30")
        self.assertEqual(r[0]["status"], "Failed"); self.assertEqual(Fake.state["publishes"], 0)

    def test_lint_catches_duplicates(self):
        rows = make_rows(2); rows[1]["headline"] = rows[0]["headline"]
        errs, _ = lint.check(rows, self.cfg)
        self.assertTrue(any("same headline" in e for e in errs))

if __name__ == "__main__":
    unittest.main()
