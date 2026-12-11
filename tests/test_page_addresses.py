"""WHICH ADDRESS A BROWSER WINDOW SHOWS, BY ITS TITLE (the user, 2026-11-29: an overview of the same page came twice -
once by its window's title, once by its address; "有extension的输入就用这个，没有用现在这个标题->网址"). The extension's word
on the tab in front first; else every page the history saw, by its title - a tab open for days too; and an overview's
place is its address, else its title without the browser's name. Everything here is made up."""

from __future__ import annotations

import json
import shutil
import socket
import tempfile
import threading
import unittest
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import support  # noqa: F401
from support import TemporaryAgent, keyed

from personalized_agent.agent.briefing import Briefing, SETTLE_SECONDS
from personalized_agent.agent.front_screen import front_now
from personalized_agent.heartbeat.activity import page_addresses as pa
from personalized_agent.platform_layer import native_host

TIDE = "https://github.com/harbour-tools/tide-app"
TIDE_TITLE = "harbour-tools/tide-app: A tide table app"
FIREFOX = " \u2014 Mozilla Firefox"


def _at(minutes: float) -> str:
    return (datetime(2026, 11, 20, tzinfo=timezone.utc) + timedelta(minutes=minutes)).isoformat()


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.db = self.app.db
        self.app.config.set("listener_enabled", True)          # the screen recorded, as the user's app has it

    def visit(self, title: str, url: str, minutes: float) -> None:
        self.db.execute("INSERT INTO raw_events (id, event_type, source, timestamp, application, data) "
                        "VALUES (?, 'browser.navigation', 'browser', ?, 'Firefox', ?)",
                        (f"event_{uuid.uuid4().hex}", _at(minutes),
                         json.dumps({"title": title, "url": url, "browser": "Firefox"})))

    def focused(self, title: str, minutes: float, application: str = "firefox.exe") -> None:
        self.db.execute("INSERT INTO raw_events (id, event_type, source, timestamp, application, data) "
                        "VALUES (?, 'application.focused', 'application', ?, ?, ?)",
                        (f"event_{uuid.uuid4().hex}", _at(minutes), application,
                         json.dumps({"window_title": title, "pid": 1})))


class ByTitleTests(_Base):
    def test_a_tab_open_for_days_is_still_known_by_its_title(self) -> None:
        """Turned back to after 514 other visits (2026-11-28): it had only its title - only the last 50 were looked at."""
        self.visit(TIDE_TITLE, TIDE, 0)
        for n in range(600):
            self.visit(f"Ferry news {n}", f"https://news.example.org/ferry/{n}", 10 + n)
        self.focused(TIDE_TITLE + FIREFOX, 5000)
        said = front_now(self.db, self.app.config)
        self.assertEqual(said["address"], TIDE)
        self.assertEqual(pa.address_for(self.db, TIDE_TITLE + FIREFOX)["how"], "title")

    def test_the_latest_address_of_a_title_and_taken_in_as_it_comes(self) -> None:
        self.visit(TIDE_TITLE, TIDE, 0)
        self.assertEqual(pa.address_for(self.db, TIDE_TITLE + FIREFOX)["url"], TIDE)
        self.visit(TIDE_TITLE, TIDE + "/tree/winter", 30)
        self.assertEqual(pa.address_for(self.db, TIDE_TITLE + FIREFOX)["url"], TIDE + "/tree/winter",
                         "a visit since the last look taken in")
        self.visit(TIDE_TITLE, TIDE + "/old", 20)                # read late, its time before the last one taken
        self.assertEqual(pa.address_for(self.db, TIDE_TITLE)["url"], TIDE + "/tree/winter", "the latest stays")

    def test_the_browsers_name_and_hidden_marks_are_not_the_pages_title(self) -> None:
        self.assertEqual(pa.page_title("\u202aTide tables\u202c - Harbour" + FIREFOX), "Tide tables - Harbour")
        self.assertEqual(pa.page_title("Tide tables - Google Chrome"), "Tide tables")
        self.assertEqual(pa.page_title("Tide tables - Microsoft\u200b Edge"), "Tide tables")
        self.assertEqual(pa.page_title("Notes - Harbour"), "Notes - Harbour", "a title's own dash stays")
        self.assertEqual(pa.without_fragment(TIDE + "#play"), TIDE)

    def test_a_title_inside_the_windows_as_edge_shows_it(self) -> None:
        self.visit("Tide tables for December", "https://tides.example.org/dec", 0)
        self.visit("News", "https://news.example.org/", 1)
        found = pa.address_for(self.db, "Tide tables for December and 2 more pages - Work - Microsoft\u200b Edge")
        self.assertEqual((found["url"], found["how"]), ("https://tides.example.org/dec", "inside"))
        self.assertEqual(pa.address_for(self.db, "News and weather - Microsoft Edge"), {},
                         "a title too plain is not looked for inside another")

    def test_only_a_browsers_window_shows_a_page(self) -> None:
        self.visit("Harbour budget 2027.pdf", "https://files.example.org/budget.pdf", 0)
        self.assertEqual(pa.address_for(self.db, "Harbour budget 2027.pdf - Adobe Acrobat", "AcroRd32.exe"), {})
        self.assertTrue(pa.address_for(self.db, "Harbour budget 2027.pdf" + FIREFOX, "firefox.exe"))


class TheExtensionFirstTests(_Base):
    def test_its_word_on_the_tab_in_front_comes_before_the_history(self) -> None:
        self.visit(TIDE_TITLE, TIDE, 0)
        self.assertTrue(pa.tab_front(self.db, "Firefox", TIDE + "/releases", TIDE_TITLE))
        found = pa.address_for(self.db, TIDE_TITLE + FIREFOX)
        self.assertEqual((found["url"], found["how"]), (TIDE + "/releases", "extension"))
        # Another tab in front now: this title by the table, which the extension's word went into too.
        pa.tab_front(self.db, "Firefox", "https://tides.example.org/", "Tide tables")
        self.assertEqual(pa.address_for(self.db, TIDE_TITLE + FIREFOX)["url"], TIDE + "/releases")
        self.assertEqual(pa.address_for(self.db, "Tide tables" + FIREFOX)["how"], "extension")

    def test_never_a_page_that_is_not_on_the_web(self) -> None:
        self.assertFalse(pa.tab_front(self.db, "Firefox", "about:preferences", "Settings"))
        self.assertFalse(pa.tab_front(self.db, "Firefox", "file:///C:/notes.txt", "notes.txt"))

    def test_said_through_the_apps_own_api(self) -> None:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.app.config.set("api_port", port)
        from personalized_agent.api.server import ApiServer
        server = ApiServer(self.app)
        server.start()
        self.addCleanup(server.stop)

        def post(front):
            request = urllib.request.Request(f"http://127.0.0.1:{port}/api/web/front",
                                             data=json.dumps({"front": front}).encode("utf-8"),
                                             headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(keyed(self.app, request), timeout=20) as response:
                return json.loads(response.read().decode("utf-8"))
        self.assertTrue(post({"url": TIDE, "title": TIDE_TITLE, "browser": "Firefox"})["kept"])
        self.assertEqual(pa.address_for(self.db, TIDE_TITLE + FIREFOX)["how"], "extension")
        self.assertFalse(post({"url": "https://ferry.example.org/", "title": "Ferry", "incognito": True})["kept"])


class _FakeApp(BaseHTTPRequestHandler):
    seen: list = []

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
        _FakeApp.seen.append((self.path, body))
        said = json.dumps({"kept": True}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(said)))
        self.end_headers()
        self.wfile.write(said)

    def log_message(self, *_args):
        pass


class TheHostTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="front-host-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        _FakeApp.seen = []

    def test_on_to_the_app_never_a_private_window_nor_a_bank_and_nothing_kept_while_it_is_off(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeApp)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        link = native_host.AppLink(f"http://127.0.0.1:{server.server_address[1]}", "k" * 43)
        said = native_host.answer({"type": "tab-front", "url": TIDE, "title": TIDE_TITLE, "browser": "Firefox"},
                                  self.dir, link=link)
        self.assertEqual((said["ok"], said["sent"], said["private"]), (True, "app", False))
        self.assertEqual(_FakeApp.seen, [("/api/web/front", {"front": {"url": TIDE, "title": TIDE_TITLE,
                                                                       "browser": "Firefox", "incognito": False}})])
        for refused in ({"url": TIDE, "title": TIDE_TITLE, "incognito": True},
                        {"url": "https://chase.com/", "title": "Accounts"}):
            self.assertEqual(native_host.answer(dict(refused, type="tab-front"), self.dir, link=link)["sent"], "")
        self.assertEqual(len(_FakeApp.seen), 1, "nothing of those sent")
        server.shutdown()
        server.server_close()
        off = native_host.AppLink(f"http://127.0.0.1:{server.server_address[1]}", "k" * 43)
        self.assertEqual(native_host.answer({"type": "tab-front", "url": TIDE, "title": TIDE_TITLE}, self.dir,
                                            link=off)["sent"], "")
        from personalized_agent.heartbeat.activity import web_records
        self.assertEqual(web_records.queued(self.dir), [], "of the moment: never queued")

    @unittest.skipUnless((Path(native_host.__file__).resolve().parents[1] / "resources" / "browser_extension"
                          / "background.js").is_file(), "the extension's sources are in the private repository alone")
    def test_the_extension_says_the_tab_in_front_never_a_private_windows(self) -> None:
        background = (Path(native_host.__file__).resolve().parents[1] / "resources" / "browser_extension"
                      / "background.js").read_text("utf-8")
        at = background.index("function sayFront(tab)")
        body = background[at:at + 600]
        self.assertIn("tab.incognito", body)
        self.assertIn('type: "tab-front"', body)
        for event in ("tabs.onActivated", "tabs.onUpdated", "windows.onFocusChanged"):
            self.assertIn(event, background)


class OnePageOneOverviewTests(_Base):
    def test_the_same_page_by_its_title_then_by_its_address_is_not_summed_up_again(self) -> None:
        """The user, 2026-11-29: one overview of the same page on 11-28 (its title alone) and 11-29 (its address)."""
        text = "Release notes: the tide table, the winter berths, the ferry timetable. " * 40
        clock = [1000.0]
        told = []
        models = type("M", (), {})()
        answers = [{"brief": True, "why": "long release notes"},
                   {"title": "Tide app", "summary": "- Winter berths\n- Ferry timetable"}]
        asked = []

        def invoke(request, role=""):
            from types import SimpleNamespace
            asked.append(request.task)
            return SimpleNamespace(text=json.dumps(answers.pop(0)))
        models.invoke = invoke
        front = {"application": "firefox.exe", "title": TIDE_TITLE + FIREFOX, "address": TIDE, "text": text}
        brief = Briefing(self.db, self.app.config, models, lambda *a, **k: told.append((a, k)),
                         front=lambda: front, clock=lambda: clock[0])
        brief.look()
        clock[0] += SETTLE_SECONDS + 1
        self.assertTrue(brief.look().get("briefed"))
        # Another page; then a day later the same page, scrolled to a part of it: the same place, the same words.
        front = {"application": "firefox.exe", "title": "Ferry news" + FIREFOX, "text": "short"}
        brief.look()
        clock[0] += 86400
        front = {"application": "firefox.exe", "title": TIDE_TITLE + FIREFOX, "address": TIDE + "#play", "text": text}
        brief.look()
        clock[0] += SETTLE_SECONDS + 1
        self.assertTrue(brief.look().get("done_already"))
        self.assertEqual(len(told), 1)
        self.assertEqual(len(asked), 2, "neither judged nor summed up again")

    def test_without_an_address_its_title_without_the_browsers_name(self) -> None:
        text = "Minutes of the harbour board: the pier, the berths, the dredging. " * 40
        clock = [1000.0]
        told = []
        answers = [{"brief": True}, {"title": "Minutes", "summary": "- The pier"}]
        models = type("M", (), {})()
        from types import SimpleNamespace
        models.invoke = lambda request, role="": SimpleNamespace(text=json.dumps(answers.pop(0)))
        front = {"application": "firefox.exe", "title": "Harbour board minutes" + FIREFOX, "text": text}
        brief = Briefing(self.db, self.app.config, models, lambda *a, **k: told.append((a, k)),
                         front=lambda: front, clock=lambda: clock[0])
        brief.look()
        clock[0] += SETTLE_SECONDS + 1
        self.assertTrue(brief.look().get("briefed"))
        self.assertEqual(told[0][1]["metadata"]["briefing"]["place"], "Harbour board minutes")
        front = {"application": "firefox.exe", "title": "Ferry news" + FIREFOX, "text": "short"}
        brief.look()
        clock[0] += 86400
        front = {"application": "chrome.exe", "title": "Harbour board minutes - Google Chrome", "text": text}
        brief.look()
        clock[0] += SETTLE_SECONDS + 1
        self.assertTrue(brief.look().get("done_already"), "the same page in another browser")


if __name__ == "__main__":
    unittest.main()
