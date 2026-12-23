"""Offline tests: a made-up homepage plus a local web server.  python3 -m unittest test_jdmc"""
import contextlib, io, json, os, tempfile, threading, unittest
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import jdmc


class Server(BaseHTTPRequestHandler):
    def do_HEAD(self):
        code = 404 if "missing" in self.path else 200
        self.send_response(code)
        self.send_header("Content-Type", "text/html" if "soft" in self.path else "application/pdf")
        self.send_header("Content-Length", "4")
        self.end_headers()

    def do_GET(self):
        self.do_HEAD()
        if "missing" not in self.path:
            self.wfile.write(b"%PDF")

    def log_message(self, *a):
        pass


def li(title, href, extra=""):
    return f'<li><a href="{href}">{title}</a>{extra}</li>'


def page(ann, events):
    return f"""<nav><a href="#a">Announcements</a><a href="/x">Home</a></nav>
    <div class="panel"><div class="head"><h3>Announcements</h3><a href="/all">View All</a></div>
      <ul>{''.join(ann)}</ul></div>
    <div class="panel"><h3> Upcoming   Events </h3><marquee><ul>{''.join(events)}</ul></marquee></div>
    <footer><a href="/f">Footer</a></footer>"""


ANN = [li("Holiday on 26.01.2026", "/notice/a b.pdf"), li("Gone notice", "/notice/missing.pdf"),
       li("Date Sheet", "/notice/one.pdf"), li("  date   SHEET ", "/notice/two.pdf"),
       li("Soft page", "/notice/soft.pdf"), li("Fifth", "/notice/5.jpg"), li("Sixth", "/notice/6.pdf")]
EVENTS = [li(f"Event {n}", f"/events/poster{n}.jpg", f' <a href="/events/e{n}.pdf">Click here</a>') for n in range(1, 7)]


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.home = f"http://127.0.0.1:{cls.srv.server_port}/"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        patch = mock.patch.object(jdmc, "HOME", self.home)
        patch.start()
        self.addCleanup(patch.stop)
        self.now = datetime(2026, 12, 24, 1, 0, tzinfo=jdmc.IST)

    def build(self, ann=ANN, events=EVENTS, old=None, later=0):
        return jdmc.build(page(ann, events), old or {}, self.now + timedelta(days=later), sleep=lambda s: None)

    def test_parse_merge_links(self):
        state, feed, report, current = self.build()
        by = {i["title"]: i for i in current}
        self.assertEqual(report["announcements"]["items"], 6)
        self.assertEqual(report["announcements"]["duplicates_merged"], 1)
        self.assertEqual(report["upcoming_events"]["items"], 6)
        self.assertEqual(len(by["Date Sheet"]["attachments"]), 2)
        self.assertEqual(len(by["Event 1"]["attachments"]), 2)
        self.assertNotIn("Click here", by)
        self.assertTrue(by["Holiday on 26.01.2026"]["attachments"][0]["url"].endswith("/notice/a%20b.pdf"))
        self.assertEqual(by["Holiday on 26.01.2026"]["parsed_title_date"], "2026-01-26")
        self.assertEqual(by["Gone notice"]["link_status"], "404")
        self.assertEqual(by["Soft page"]["link_status"], "other")
        self.assertEqual(report["attachments_404"], 1)
        self.assertTrue(all(i["backfill"] for i in current))
        self.assertEqual(next(n for n in feed if n["title"] == "Gone notice")["url"], self.home)

    def test_new_item_goes_first(self):
        state, *_ = self.build()
        state2, feed, _, _ = self.build(ann=[li("Brand new", "/notice/new.pdf")] + ANN, old={"items": state}, later=1)
        self.assertEqual(feed[0]["title"], "Brand new")
        self.assertFalse(feed[0]["backfill"])
        self.assertEqual(len(state2), len(state) + 1)

    def test_removed_item_stays_in_state(self):
        state, *_ = self.build()
        state2, feed, _, _ = self.build(ann=ANN[1:], old={"items": state})
        self.assertIn("Holiday on 26.01.2026", [i["title"] for i in state2])
        self.assertNotIn("Holiday on 26.01.2026", [i["title"] for i in feed])

    def test_broken_page_raises(self):
        with self.assertRaises(RuntimeError):
            self.build(events=[])

    def test_files_written_once_and_kept_on_failure(self):
        with tempfile.TemporaryDirectory() as d, contextlib.chdir(d), contextlib.redirect_stdout(io.StringIO()):
            with open("p.html", "w") as f:
                f.write(page(ANN, EVENTS))
            self.assertEqual(jdmc.main(["--from-file", "p.html"]), 0)
            first = open(jdmc.FEED_OUT).read()
            self.assertEqual(jdmc.main(["--from-file", "p.html"]), 0)
            self.assertEqual(open(jdmc.FEED_OUT).read(), first)
            with open("p.html", "w") as f:
                f.write("<h1>Server error</h1>")
            self.assertEqual(jdmc.main(["--from-file", "p.html"]), 1)
            self.assertEqual(open(jdmc.FEED_OUT).read(), first)
            self.assertEqual(json.loads(first)["college"], "janki-devi")


if __name__ == "__main__":
    unittest.main()
