"""The drawer's own window never shown empty (the user, 2026-11-24: a black, empty box at the side panel's left - "这个
左边的那个框"; the fix: "可以"). Its page may still be loading after a start, and what it is told then is lost: it is
counted open before it is shown, told which again once shown, and hides itself if it stands shown with nothing."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest

import support

NOTES = (support.ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")


def _function(name: str) -> str:
    start = NOTES.index(f"function {name}(")
    if NOTES[max(0, start - 6):start] == "async ":
        start -= 6
    depth, at = 0, NOTES.index("{", NOTES.index(")", start))
    for i in range(at, len(NOTES)):
        depth += {"{": 1, "}": -1}.get(NOTES[i], 0)
        if depth == 0:
            return NOTES[start:i + 1]
    raise ValueError(name)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class DrawerNeverEmptyTest(unittest.TestCase):
    def run_node(self, shown: bool) -> dict:
        script = f"""
const said = [];
let onWhenAsked = null;
const SIDE_DRAWER_PAGE = false;
let sideDrawerNow = "ongoing";
const sideApart = {{ on: false, channel: undefined }};
function sideApartChannel() {{ return {{}}; }}
function sideApartSay(one) {{ said.push(one); }}
function sideTrail() {{}}
function sideDrawerSizeKept() {{ return "full"; }}
const api = {{ post: async () => {{ onWhenAsked = sideApart.on; return {json.dumps({"apart": shown})}; }} }};
{_function("sideApartOpen")}
sideApartOpen("ongoing", 600, {{ ongoing: "w1" }}).then((out) => {{
  console.log(JSON.stringify({{ out, said, onWhenAsked, on: sideApart.on }}));
}});
"""
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout.strip().splitlines()[-1])

    def test_counted_open_before_shown_and_told_again_once_shown(self) -> None:
        got = self.run_node(True)
        self.assertTrue(got["out"])
        self.assertTrue(got["onWhenAsked"], "a hello from its page while it is being shown is answered")
        self.assertEqual(got["said"], [{"open": "ongoing", "ongoing": "w1"}, {"open": "ongoing", "ongoing": "w1"}])

    def test_not_shown_it_is_shut_and_not_counted_open(self) -> None:
        got = self.run_node(False)
        self.assertFalse(got["out"])
        self.assertFalse(got["on"])
        self.assertTrue(got["said"][-1]["close"])
        self.assertIn("could not be shown", got["said"][-1]["by"], "its reason, for the log (f58ad85)")

    def test_its_page_hides_itself_when_shown_empty(self) -> None:
        boot = _function("sideDrawerPageBoot")
        self.assertIn("visibilitychange", boot)
        self.assertIn("sideHideView()", boot)
        self.assertIn("SIDE_DRAWER_EMPTY_WAIT", boot)
        opened = _function("sideDrawerPageOpen")
        self.assertIn("if (sideDrawerPageEmpty()) sideHideView()", opened)

    def test_hidden_by_the_desktop_it_does_not_take_itself_for_shown(self) -> None:
        """The user, 2026-11-27: its window hidden by SW_HIDE, its browser still said "visible" - it took itself for shown
        and empty, hid itself and told the log every 3 s, all day. Hidden by itself it waits to be opened (or shown
        again, asked now and then), and it asks the screen before it says it stands shown."""
        boot = _function("sideDrawerPageBoot")
        self.assertIn("if (!(await sideDrawerWindowShown())) { emptyLooks = 0; return; }", boot)
        self.assertIn("if (sideDrawerSelfHidden) {", boot)
        self.assertIn("if (document.hidden || sideDrawerSelfHidden || !sideDrawerPageEmpty()) return;", boot)
        self.assertIn("sideDrawerSelfHidden = false;", _function("sideDrawerPageOpen"))
        self.assertIn("sideDrawerSelfHidden = true;", _function("sideHideView"))

    def test_the_screen_says_whether_its_window_is_shown(self) -> None:
        from support import TemporaryAgent
        from personalized_agent.api.routes import build_routes
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        app = agent.app
        route = build_routes(app)[("GET", "/api/side/drawer_window")]
        app.drawer_window_shown = lambda: False
        self.assertEqual(route(None), {"shown": False})
        app.drawer_window_shown = lambda: True
        self.assertEqual(route(None), {"shown": True})
        del app.drawer_window_shown
        self.assertEqual(route(None), {"shown": True}, "not told: its page's own word stands")


if __name__ == "__main__":
    unittest.main()
