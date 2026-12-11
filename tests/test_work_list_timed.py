"""THE WORK LIST TIMED (the user, 2026-12-08: "为什么这个panel点击，加载个work 这么慢" - "先量：只在 Debugger 版本里给这个接口和
"点击到列表画出来"各加一行计时"): the server's parts in the log and to the page, the page's own steps in its trail - in a
build with the Debugger only."""

from __future__ import annotations

import unittest
from unittest import mock

import support  # noqa: F401
from support import ROOT, TemporaryAgent

NOTES = ROOT / "personalized_agent" / "api" / "web" / "notes.js"


def _function(js: str, name: str) -> str:
    start = js.index(f"function {name}(")
    return js[start:js.index("\n}\n", start)]


class TheServerTimesItsPartsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def _route(self, debugger: bool):
        from personalized_agent.api import routes
        with mock.patch.object(routes, "debugger_available", lambda: debugger):
            return routes.build_routes(self.app)[("GET", "/api/work/ongoing")]

    def test_with_the_debugger_each_part_said_in_the_log_and_to_the_page(self) -> None:
        route = self._route(True)
        with self.assertLogs("personalized_agent.api.routes", level="INFO") as logs:
            said = route(None)
        timing = said["timing"]
        for part in ("works_ms", "cards_ms", "routines_ms", "trash_ms", "waiting_ms", "rest_ms", "total_ms", "kb"):
            self.assertIn(part, timing)
        self.assertEqual((timing["works"], timing["cards"], timing["waiting"]), (0, 0, 0), "how many, beside the times")
        self.assertNotIn("_timing", said)
        self.assertTrue(any("work list served: works 0" in line for line in logs.output))

    def test_without_the_debugger_nothing_of_it(self) -> None:
        route = self._route(False)
        with mock.patch("personalized_agent.api.routes.log") as log:
            said = route(None)
        self.assertNotIn("timing", said)
        self.assertNotIn("_timing", said)
        self.assertFalse([call for call in log.info.call_args_list if "work list served" in str(call)])
        self.assertEqual(said["works"], [])


class ThePageTimesFromThePressTests(unittest.TestCase):
    def test_the_press_told_with_open_and_the_list_timed_in_the_trail_only(self) -> None:
        js = NOTES.read_text(encoding="utf-8")
        self.assertIn("if (SIDE_TRAIL_ON !== false) sideClickedAt = Date.now();", _function(js, "sideDrawer"))
        say = _function(js, "sideApartSay")
        self.assertIn("said.open && SIDE_TRAIL_ON !== false && sideClickedAt", say)
        self.assertIn("said = { ...said, clicked: sideClickedAt };", say)
        self.assertIn("sideOngoingList(Number((said && said.clicked) || 0))", _function(js, "sideDrawerPageOpen"))
        listing = _function(js, "sideOngoingList")
        self.assertIn("const timed = SIDE_TRAIL_ON !== false;", listing)
        self.assertIn("if (timed) sideOngoingTimed(clicked, asked, answered, redrawn, said && said.timing);", listing)
        timed = _function(js, "sideOngoingTimed")
        self.assertIn("requestAnimationFrame(() => requestAnimationFrame(", timed, "on screen: a frame drawn after")
        self.assertIn("sideTrail(`work list timed:", timed, "said by the trail, which a build without the Debugger "
                      "never sends")


class ReadOnceAndLightTests(unittest.TestCase):
    """The user, 2026-12-08, the times read (each thing's every run read whole, two or three times over): "3个都改"."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def _run(self, ident: str, plan: str) -> None:
        self.app.db.execute("INSERT INTO work_runs (id, unit_id, status, plan, log, started_at, updated_at) "
                            "VALUES (?, 'unit_x', 'done', ?, ?, '2026-12-08T08:00:00+00:00', '2026-12-08T08:00:00+00:00')",
                            (ident, plan, '["a long log line"]'))

    def test_a_runs_handed_list_read_alone(self) -> None:
        self._run("run_a", '{"rounds": [{"objective": "read the kelp notes"}], '
                           '"handed": [{"kind": "note", "title": "Kelp notes"}]}')
        self.assertEqual(self.app.work.handed_of("run_a"), [{"kind": "note", "title": "Kelp notes"}])
        self._run("run_b", '{"rounds": []}')
        self.assertEqual(self.app.work.handed_of("run_b"), [], "none handed")
        self._run("run_c", "not json")
        self.assertEqual(self.app.work.handed_of("run_c"), [], "a plan SQLite cannot read: the whole run, as before")
        self.assertIsNone(self.app.work.handed_of("run_none"))

    def test_the_record_reads_the_handed_lists_never_the_whole_runs(self) -> None:
        self._run("run_1", '{"handed": [{"kind": "note", "title": "Gull count"}]}')
        self._run("run_2", '{"handed": [{"kind": "note", "title": "Gull count"}, {"kind": "mail", "title": "To the warden"}]}')
        record = self.app.work_record
        with mock.patch.object(record, "runs_of", lambda _thing: ["run_1", "run_2"]), \
                mock.patch.object(self.app.work, "run", side_effect=AssertionError("a whole run read")):
            said = record.handed("th_gulls")
        self.assertEqual([(one["run"], one["title"]) for one in said["current"]],
                         [("run_2", "Gull count"), ("run_2", "To the warden")], "the later in the earlier's place")

    def test_a_things_state_reads_what_it_handed_once(self) -> None:
        source = (ROOT / "personalized_agent" / "agent" / "work" / "chat_work.py").read_text(encoding="utf-8")
        start = source.index("    def _thing_state(")
        body = source[start:source.index("\n    def ", start + 10)]
        self.assertEqual(body.count("self._made_of("), 1)
        self.assertEqual(body.count("**made"), 2, "done or closed, and its run done: the same reading")


class AskedOnceTests(unittest.TestCase):
    def test_told_again_while_it_reads_and_the_drawer_page_never_counts(self) -> None:
        js = NOTES.read_text(encoding="utf-8")
        opening = _function(js, "sideDrawerPageOpen")
        self.assertIn("else if (!sideOngoingOpening) {", opening)
        self.assertIn(".finally(() => { sideOngoingOpening = null; });", opening)
        self.assertIn("if (!SIDE_DRAWER_PAGE) sideOngoingLoad();", js, "the rail's count: the panel's alone")


if __name__ == "__main__":
    unittest.main()
