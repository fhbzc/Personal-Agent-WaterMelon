"""The user, 2026-12-11: "电脑上也要考虑耗电问题" - what looked every few hundred ms all day looks quickly only while the user
is at the computer, is woken when there is something for it, and sleeps while the side panel is put away."""

from __future__ import annotations

import queue
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from personalized_agent.platform_layer import power, window_events
from personalized_agent.ui import wake

ROOT = Path(__file__).resolve().parents[1] / "personalized_agent"
WEB = ROOT / "api" / "web"


class HowOftenTests(unittest.TestCase):
    def test_quick_while_at_the_computer_slower_left_alone_slowest_away_twice_on_battery(self) -> None:
        for idle, battery, want in ((0.5, False, 200), (20.0, False, 1000), (600.0, False, 3000), (None, False, 200),
                                    (0.5, True, 400), (600.0, True, 6000)):
            with self.subTest(idle=idle, battery=battery), \
                    mock.patch.object(power, "seconds_since_input", return_value=idle), \
                    mock.patch.object(power, "on_battery", return_value=battery):
                self.assertEqual(power.every(200, 1000, 3000), want)
        with mock.patch.object(power, "seconds_since_input", return_value=600.0), \
                mock.patch.object(power, "on_battery", return_value=False):
            self.assertEqual(power.every(200, 1000), 1000, "no away of its own: as left alone")

    def test_whether_on_battery_is_read_once_a_minute(self) -> None:
        read = []
        fake = SimpleNamespace(sensors_battery=lambda: read.append(1) or SimpleNamespace(power_plugged=False))
        with mock.patch.dict(sys.modules, {"psutil": fake}), mock.patch.dict(power._battery, {"at": -1e9, "on": False}):
            self.assertTrue(power.on_battery())
            self.assertTrue(power.on_battery())
        self.assertEqual(len(read), 1)


class WakerTests(unittest.TestCase):
    def _root(self):
        done = []
        return SimpleNamespace(after=lambda _ms, then: (done.append(then), then())), done

    def test_each_name_said_done_once_on_tks_thread_however_often_it_was_said(self) -> None:
        root, _done = self._root()
        waker = wake.Waker(root)
        did = []
        waker.on("queue", lambda: did.append("queue"))
        waker.on("windows", lambda: did.append("windows"))
        with mock.patch.object(wake, "PROVE_AFTER_SECONDS", 0.0), mock.patch.object(wake, "GATHER_SECONDS", 0.05):
            waker.start()
            for _ in range(20):
                if waker.proven:
                    break
                time.sleep(0.02)
            self.assertTrue(waker.usable, "a call from another thread reached it")
            for _ in range(5):
                waker.wake("queue")
                waker.wake("windows")
            for _ in range(50):
                if len(did) >= 2:
                    break
                time.sleep(0.02)
            time.sleep(0.1)
        waker.end()
        self.assertEqual(sorted(did), ["queue", "windows"], "a burst done once each")

    def test_never_reached_it_looks_as_before(self) -> None:
        def refused(_ms, _then):
            raise RuntimeError("main thread is not in main loop")
        waker = wake.Waker(SimpleNamespace(after=refused))
        with mock.patch.object(wake, "PROVE_AFTER_SECONDS", 0.0):
            waker.start()
            waker._thread.join(2)
        self.assertIs(waker.proven, False)
        self.assertFalse(waker.usable)

    def test_what_is_put_in_the_queue_wakes_it(self) -> None:
        said = []
        waking = wake.WakingQueue(queue.Queue(), SimpleNamespace(wake=said.append))
        waking.put(("call", None))
        self.assertEqual((said, waking.get_nowait()), (["queue"], ("call", None)))
        self.assertTrue(waking.empty())


class WindowEventsTests(unittest.TestCase):
    def test_only_whole_windows_count(self) -> None:
        root_of = {10: 10, 11: 10}.get
        self.assertTrue(window_events.whole_window(window_events.EVENT_OBJECT_LOCATIONCHANGE, 10, 0, root_of))
        self.assertFalse(window_events.whole_window(window_events.EVENT_OBJECT_LOCATIONCHANGE, 11, 0, root_of),
                         "a control inside it (WebView2's)")
        self.assertFalse(window_events.whole_window(window_events.EVENT_OBJECT_LOCATIONCHANGE, 10, -8, root_of),
                         "its caret")
        self.assertFalse(window_events.whole_window(window_events.EVENT_OBJECT_SHOW, 0, 0, root_of))
        self.assertTrue(window_events.whole_window(window_events.EVENT_SYSTEM_FOREGROUND, 0, 0, root_of))


class TheWindowThreadTests(unittest.TestCase):
    def _desk(self, told: bool):
        from personalized_agent.ui.desktop import DesktopAgent
        waker = SimpleNamespace(usable=told)
        return DesktopAgent, SimpleNamespace(
            _waker=waker, _window_events_stop=(lambda: None) if told else None, _window_events_pid=42 if told else 0,
            SIDE_EDGE_EVERY_MS=DesktopAgent.SIDE_EDGE_EVERY_MS, NOTES_WATCH_MS=DesktopAgent.NOTES_WATCH_MS,
            SIDE_TAB_ON_TOP_MS=DesktopAgent.SIDE_TAB_ON_TOP_MS, DRAIN_EVERY_MS=DesktopAgent.DRAIN_EVERY_MS,
            DRAIN_WOKEN_EVERY_MS=DesktopAgent.DRAIN_WOKEN_EVERY_MS, POINTER_EVERY_MS=DesktopAgent.POINTER_EVERY_MS,
            POINTER_IDLE_MS=DesktopAgent.POINTER_IDLE_MS, POINTER_AWAY_MS=DesktopAgent.POINTER_AWAY_MS)

    def test_told_by_windows_its_loops_look_seldom_and_as_before_when_not(self) -> None:
        with mock.patch.object(power, "seconds_since_input", return_value=0.0), \
                mock.patch.object(power, "on_battery", return_value=False):
            agent, told = self._desk(True)
            _, untold = self._desk(False)
            self.assertEqual(agent._side_edge_every(told), agent.SIDE_EDGE_TOLD_MS[0])
            self.assertEqual(agent._side_edge_every(untold), 300, "as before")
            self.assertEqual(agent._notes_watch_every(told), agent.NOTES_TOLD_MS[0])
            self.assertEqual(agent._notes_watch_every(untold), agent.NOTES_WATCH_MS)
            self.assertEqual(agent._side_tab_on_top_every(told), agent.SIDE_TAB_TOLD_MS[0])
            self.assertEqual(agent._side_tab_on_top_every(untold), agent.SIDE_TAB_ON_TOP_MS)
            self.assertEqual((agent._drain_every(told), agent._drain_every(untold)), (2000, 150))
            self.assertEqual((agent._drawer_check_every(told), agent._drawer_check_every(untold)),
                             (1, agent.DRAWER_CHECK_EVERY))
        self.assertGreater(agent.SIDE_EDGE_TOLD_MS[0], agent.SIDE_EDGE_EVERY_MS * 4)

    def test_the_pointer_quick_only_while_the_user_is_at_the_computer(self) -> None:
        agent, desk = self._desk(True)
        with mock.patch.object(power, "on_battery", return_value=False):
            for idle, want in ((0.1, 200), (30.0, 1000), (900.0, 3000)):
                with mock.patch.object(power, "seconds_since_input", return_value=idle):
                    self.assertEqual(agent._pointer_every(desk), want)

    def test_windows_moving_followed_at_most_every_100_ms_the_last_always(self) -> None:
        from personalized_agent.ui.desktop import DesktopAgent
        later, followed = [], []
        desk = SimpleNamespace(WINDOWS_CHANGED_LEAST_MS=100, _notes_watching=False, _side_tab_watching=False,
                               root=SimpleNamespace(after=lambda ms, then: later.append((ms, then))))
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(DesktopAgent, "_side_edge_follow",
                                  lambda self, by_event=False: followed.append(by_event)):
            DesktopAgent._windows_changed(desk)
            DesktopAgent._windows_changed(desk)
            DesktopAgent._windows_changed(desk)
            self.assertEqual(followed, [True], "once at once, told by Windows")
            self.assertEqual(len(later), 1, "the rest gathered into one a little later")
            desk._windows_changed_at = 0.0
            later[0][1]()
            self.assertEqual(followed, [True, True], "the last done")

    def test_told_its_edges_follow_without_starting_another_loop(self) -> None:
        import inspect

        from personalized_agent.ui.desktop import DesktopAgent
        source = inspect.getsource(DesktopAgent._side_edge_follow)
        self.assertIn("if by_event:\n            return", source)
        self.assertIn("if not by_event and not self._drawer_looks:", source, "what mends at its own looks")
        self.assertIn("DesktopAgent._window_events_kept(self)", source)
        run = inspect.getsource(DesktopAgent.run)
        self.assertLess(run.index("if DesktopAgent._debugger_built():"), run.index("self._stalls.start(self.root)"),
                        "the stall watch in a build with the Debugger only")
        self.assertIn("waker.start()", run)
        self.assertIn('self.queue = WakingQueue(self.queue, self._waker)', inspect.getsource(DesktopAgent.__init__))


class TheScreenshotHelperTests(unittest.TestCase):
    def test_woken_by_the_line_it_reads_not_looking_a_hundred_times_a_second(self) -> None:
        from personalized_agent.ui import snip
        self.assertGreaterEqual(snip.LISTEN_WOKEN_MS, 1000)
        source = (ROOT / "ui" / "snip.py").read_text(encoding="utf-8")
        reads = source[source.index("    def read() -> None:"):source.index('threading.Thread(target=read, name="asked"')]
        self.assertIn("asked.put(line)\n            wake()", reads)
        self.assertIn('host.after(LISTEN_WOKEN_MS if kept["woken"] else LISTEN_MS, listen)', source)


class TheListenerTests(unittest.TestCase):
    def test_away_the_window_in_front_is_looked_at_less_often(self) -> None:
        from personalized_agent.listener.providers import application
        self.assertGreater(application.AWAY_TIMES, 1)
        source = (ROOT / "listener" / "providers" / "application.py").read_text(encoding="utf-8")
        self.assertIn("power.every(", source)


class ThePageSleepsTests(unittest.TestCase):
    def test_put_away_its_looks_stop_and_nothing_moves(self) -> None:
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertLess(notes.index("var SIDE_SLEEPERS = [];"), notes.index("sideEvery(sideReadSweep"),
                        "made before the first look is")
        # (sideUnusedTick went with the chat that opened by itself, 2026-12-14.)
        self.assertNotIn("sideUnusedTick", notes)
        for look in ("sideEvery(sideReadSweep, SIDE_READ_TICK_MS, true);",
                     "sideEvery(sideFront, SIDE_FRONT_MS, true);",
                     "sideEvery(() => { if (!document.hidden) sideTasksLoad(); }, SIDE_TASKS_LOOK_MS, true);",
                     "sideEvery(() => { if (!document.hidden) { loadNotes(); sideActionsLoad(); } }, NOTES_LOOK_MS, true);"):
            self.assertIn(look, notes)
        peeking = notes[notes.index("function sidePeeking(peeking) {"):notes.index("/* Words still coming")]
        self.assertIn("if (!SIDE_DRAWER_PAGE) sideSleep(peeking);", peeking)
        shut = notes[notes.index("function sideDrawerPageShut(by) {"):]
        self.assertIn("sideSleep(true);", shut[:shut.index("\n}")])
        self.assertIn("html.side-asleep *", (WEB / "styles.css").read_text(encoding="utf-8"))

    def test_the_drawers_empty_look_a_while_not_all_day_its_standing_said_with_the_debugger_only(self) -> None:
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        boot = notes[notes.index("function sideDrawerPageBoot() {"):notes.index("var sideDrawerLookAwhile = () => {};")]
        self.assertIn('if (SIDE_TRAIL_ON === true) {\n      const now = sideTrailState();', boot)
        self.assertIn("if (SIDE_TRAIL_ON !== true) left -= 1;", boot, "all the time in a Debugger build only")
        self.assertIn('sideDrawerLookAwhile("loaded");', boot)
        self.assertIn('sideDrawerLookAwhile("opened");', notes)
        self.assertIn('sideDrawerLookAwhile("emptied");', notes)
        self.assertIn('setInterval(() => { if (!every) look(true); }, SIDE_DRAWER_QUIET_MS);', boot)

    def test_the_page_sleeps_and_wakes(self) -> None:
        import shutil
        import subprocess
        if not shutil.which("node"):
            self.skipTest("no node here")
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        block = notes[notes.index("var SIDE_SLEEPERS = [];"):notes.index("const notesState")]
        script = """
const ticks = {};
const timers = new Map(); let next = 1;
globalThis.setInterval = (work, ms) => { const id = next++; timers.set(id, work); return id; };
globalThis.clearInterval = (id) => { timers.delete(id); };
const classes = new Set();
globalThis.document = { documentElement: { classList: { toggle: (name, on) => on ? classes.add(name) : classes.delete(name) } } };
globalThis.performance = { now: () => 1 };
""" + block + """
sideEvery(() => { ticks.a = (ticks.a || 0) + 1; }, 500, true);
sideEvery(() => { ticks.b = (ticks.b || 0) + 1; }, 30000);
const awake = timers.size;
sideSleep(true);
const asleep = timers.size;
const pausedClass = classes.has("side-asleep");
sideSleep(false);
console.log(JSON.stringify({ awake, asleep, pausedClass, after: timers.size, ticks, still: classes.has("side-asleep") }));
"""
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        said = __import__("json").loads(out.stdout)
        self.assertEqual((said["awake"], said["asleep"], said["after"]), (2, 0, 2))
        self.assertTrue(said["pausedClass"])
        self.assertFalse(said["still"])
        self.assertEqual(said["ticks"], {"a": 1}, "those marked now looked at once as it wakes; the others at their turn")


if __name__ == "__main__":
    unittest.main()
