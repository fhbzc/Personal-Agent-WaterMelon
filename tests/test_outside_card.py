"""A WORK'S COMMAND OUTSIDE ITS SANDBOX, ASKED ON A CARD THAT LASTS (common/action_requests.py `request_outside`; the user,
2026-12-10: "把卡存进数据库，重启后还是同一张。你点了就跑一次，结果交回给 work"; "关掉 5 分钟上限"): waited for with no limit, the same
card after a restart, run once by the application at the click, its work told what it printed. The commands run are harmless
ones in a temporary folder."""
from __future__ import annotations

import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support
from support import ROOT

from personalized_agent.agent.work import runner, tools as tools_module
from personalized_agent.agent.work.tools import WorkTools
from personalized_agent.common.action_requests import ActionRequestError

SHELL = "cmd" if sys.platform == "win32" else "bash"


class OutsideCardTests(unittest.TestCase):
    def setUp(self) -> None:
        fixture = support.TemporaryAgent()
        self.addCleanup(fixture.cleanup)
        self.app = fixture.app
        self.store = self.app.action_requests
        self.out = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.out.cleanup)
        self.folder = Path(self.out.name)
        self.going, self.told = False, []
        for name, value in (("run_going", lambda run: self.going),):
            patched = mock.patch.object(self.app.work, name, value)
            patched.start()
            self.addCleanup(patched.stop)
        patched = mock.patch.object(self.app, "continue_work",
                                    lambda run, said, title="": self.told.append((run, said)) or "resumed")
        patched.start()
        self.addCleanup(patched.stop)
        for where, name, value in ((tools_module, "ACTION_LOOK_SECONDS", 0.05),
                                   (type(self.app), "APPROVED_WATCH_SECONDS", 0.05),
                                   (type(self.app), "OUTSIDE_LEFT_SECONDS", 0.0)):
            patched = mock.patch.object(where, name, value)
            patched.start()
            self.addCleanup(patched.stop)

    def run_of(self, plan=None):
        """A run with its own memory - another object each time, as after a restart - the same id."""
        tools = WorkTools.__new__(WorkTools)
        tools.action_requests, tools.run_id, tools._requests_told = self.store, "run_lamp", set()
        tools.asked_for = {"project": "th_lamp", "title": "Lamp patrol"}
        run = SimpleNamespace(id="run_lamp", folder=self.folder, plan=plan if plan is not None else {}, _judged={},
                              _helpers_lock=threading.Lock(), _answer_lock=threading.Lock(), _answers={}, waited=0.0,
                              stop_now=False, stopping=False, pause_asked=False, status="running", activity="",
                              tools=tools, owner=SimpleNamespace(save=lambda run: None), changed=[],
                              runtime=SimpleNamespace(policy=self.app.policy))
        run._event = run._note = lambda *a, **k: None
        run._changed = lambda *a, **k: run.changed.append(a)
        for name in ("_unconfined_places", "_denied", "_command_asked", "_request_approval", "_on_its_card",
                     "_await_action"):
            setattr(run, name, getattr(runner.Run, name).__get__(run))
        return run

    def args(self, command="echo lit>> lamp.txt& echo the lamp is lit", **more):
        command = command if SHELL == "cmd" else command.replace("&", ";")
        return {"command": command, "shell": SHELL, "cwd": str(self.folder), "why": "the round the user asked for",
                "acts": "lights the lamp", **more}

    def asking(self, run, args):
        """The tool call on a thread of its own - as the client waits for it: (thread, what it gave)."""
        said = {}
        thread = threading.Thread(target=lambda: said.update(run._request_approval(args)), daemon=True)
        thread.start()
        return thread, said

    def card(self, count=1):
        for _ in range(200):
            rows = [one for one in self.store.pending() if one["kind"] == "outside"]
            if len(rows) >= count:
                return rows[-1]
            time.sleep(0.02)
        self.fail("no card came")

    def click(self, ident, yes=True, words=""):
        self.app.action_request_answered(self.store.answer_by_click(ident, yes, words))

    def until(self, what):
        for _ in range(300):
            if what():
                return
            time.sleep(0.02)
        self.fail("it did not come")

    def lit(self):
        made = self.folder / "lamp.txt"
        return len(made.read_text().split()) if made.is_file() else 0

    # -- the click while it waits ------------------------------------------------------------------------------------
    def test_waited_for_run_once_at_the_click_and_its_work_given_what_it_printed(self) -> None:
        self.going = True
        run = self.run_of()
        thread, said = self.asking(run, self.args())
        card = self.card()
        self.assertEqual((card["run"], card["project"], card["asks"]["shell"]), ("run_lamp", "th_lamp", SHELL))
        self.until(lambda: run.status == runner.WAITING)
        self.assertEqual(run.plan["approvals"][0]["status"], runner.PENDING)
        self.assertEqual(self.lit(), 0, "not before the click")
        self.click(card["id"])
        thread.join(20)
        self.assertTrue(said["approved"], said)
        self.assertEqual((said["returncode"], said["ok"]), (0, True))
        self.assertIn("the lamp is lit", said["output"])
        self.assertEqual(self.lit(), 1)
        self.assertEqual(run.plan["approvals"][0]["status"], "done")
        self.assertEqual(len(run.changed), 1)
        time.sleep(0.3)
        self.assertEqual(self.told, [], "heard by its call: not told a second time")
        self.assertEqual(run.tools._requests_heard(), [], "nor with its next tool")
        with self.assertRaises(ActionRequestError):
            self.store.answer_by_click(card["id"], True)
        self.app._outside_answered(dict(card, status="approved"))
        self.assertEqual(self.lit(), 1, "once, whatever comes")

    def test_declined_with_words(self) -> None:
        self.going = True
        run = self.run_of()
        thread, said = self.asking(run, self.args())
        self.click(self.card()["id"], False, "Only after six.")
        thread.join(10)
        self.assertFalse(said["approved"])
        self.assertIn("Only after six.", said["said"])
        self.assertEqual((run.plan["approvals"][0]["status"], self.lit(), self.told), (runner.DENIED, 0, []))

    # -- a restart between ---------------------------------------------------------------------------------------------
    def test_after_a_restart_it_is_the_same_card(self) -> None:
        self.going = True
        first = self.run_of()
        thread, _said = self.asking(first, self.args())
        card = self.card()
        first.stopping = True                              # its process gone
        thread.join(5)
        plan = dict(first.plan)
        plan["approvals"][0]["status"] = runner.PENDING    # as it was kept when it was cut off
        self.assertTrue(runner._settle_requests(plan, "the application closed while it waited"))
        self.assertEqual(plan["approvals"][0]["status"], runner.ON_ITS_CARD)
        self.assertEqual(self.store.get(card["id"])["status"], "pending", "its card waits on")
        # asked anew in other words: told of the one that waits, no second card
        again = self.run_of(plan)
        other = again._request_approval(self.args("echo lit>> lamp.txt& echo lit now"))
        self.assertEqual([one["id"] for one in other["waiting"]], [card["id"]])
        self.assertEqual(len(self.store.of_run("run_lamp")), 1)
        # the same command, or its id alone: that card
        for args in (self.args(), {"id": card["id"]}):
            run = self.run_of(plan)
            thread, said = self.asking(run, args)
            self.until(lambda: run.status == runner.WAITING)
            self.assertEqual([one["id"] for one in self.store.of_run("run_lamp")], [card["id"]])
            if "id" not in args:
                run.stopping = True
                thread.join(5)
        self.click(card["id"])
        thread.join(20)
        self.assertTrue(said["approved"], said)
        self.assertEqual((self.lit(), len(plan["approvals"])), (1, 1))

    def test_another_command_in_its_place(self) -> None:
        first = self.run_of()
        thread, _said = self.asking(first, self.args())
        old = self.card()
        first.stopping = True
        thread.join(5)
        run = self.run_of(first.plan)
        self.assertIn("no command of this work", run._request_approval(self.args("echo b", instead_of="areq_none"))["error"])
        self.assertIn("no command of this work", run._request_approval({"id": "areq_none"})["error"])
        thread, _said = self.asking(run, self.args("echo b", instead_of=old["id"]))
        self.until(lambda: self.store.get(old["id"])["status"] == "expired")
        new = self.card()
        self.assertNotEqual(new["id"], old["id"])
        self.assertEqual(new["asks"]["shows"], "echo b")
        run.stopping = True
        thread.join(5)

    def test_clicked_with_its_run_gone_it_runs_once_and_the_work_is_carried_on_with_it(self) -> None:
        run = self.run_of()
        thread, _said = self.asking(run, self.args())
        card = self.card()
        run.stopping = True
        thread.join(5)
        self.click(card["id"])
        self.until(lambda: self.told)
        self.assertEqual(self.lit(), 1)
        self.assertEqual(self.told[0][0], "run_lamp")
        for words in ("APPROVED IT BY THEIR CLICK", "the lamp is lit", "Exit code 0", "do not run or ask for it again"):
            self.assertIn(words, self.told[0][1])
        self.until(lambda: self.store.get(card["id"])["asks"].get("told"))
        self.assertEqual(self.run_of().tools._requests_heard(), [], "told once")
        self.assertEqual(self.store.outside_untold(), [])

    def test_a_run_going_but_not_waiting_hears_it_with_its_next_tool(self) -> None:
        self.going = True
        run = self.run_of()
        thread, _said = self.asking(run, self.args())
        card = self.card()
        run.stopping = True
        thread.join(5)
        self.click(card["id"])
        self.until(lambda: "result" in self.store.get(card["id"])["asks"])
        heard = self.run_of().tools._requests_heard()
        self.assertEqual(len(heard), 1)
        self.assertIn("the lamp is lit", heard[0])
        time.sleep(0.2)
        self.assertEqual(self.told, [])

    def test_what_was_left_when_the_application_closed(self) -> None:
        made = [self.store.request_outside(f"echo {n}> lamp{n}.txt", SHELL, str(self.folder), "why", run=f"run_{n}")
                for n in (1, 2)]
        for one in made:
            self.store.answer_by_click(one["id"], True)
        self.store.used_now(made[1]["id"])                 # begun, its end never kept
        self.app._outside_left()
        self.until(lambda: len(self.told) == 2)
        said = dict(self.told)
        self.assertTrue((self.folder / "lamp1.txt").is_file(), "approved and not begun: run now")
        self.assertFalse((self.folder / "lamp2.txt").is_file(), "begun already: never again")
        self.assertIn("whether it finished is not known", said["run_2"])

    # -- when it ends --------------------------------------------------------------------------------------------------
    def test_it_never_runs_out_and_ends_with_the_users_stop_alone(self) -> None:
        card = self.store.request_outside("echo a", SHELL, str(self.folder), "why", run="run_lamp")
        mail = self.store.request("send", "Send the note", "why", "Sends it", run="run_lamp")
        later = datetime.now(timezone.utc) + timedelta(days=60)
        with mock.patch.object(self.store, "now", lambda: later):
            self.assertEqual(self.store.get(card["id"])["status"], "pending")
            self.assertEqual(self.store.get(mail["id"])["status"], "expired")
        work = self.app.work
        with mock.patch.dict(work._running, {"run_lamp": mock.Mock()}):
            work.stop("run_lamp")                          # set aside for another
            self.assertEqual(self.store.get(card["id"])["status"], "pending")
            work.interrupt("run_lamp")                     # the user's own stop
        self.assertEqual(self.store.get(card["id"])["status"], "expired")
        self.assertIn("stopped by the user", self.store.get(card["id"])["note"])

    def test_never_made_but_where_the_command_is_checked_and_never_reaches_what_is_kept(self) -> None:
        with self.assertRaisesRegex(ActionRequestError, "request_approval"):
            self.store.request("outside", "Run it", "why", "Runs it", shows="echo a")
        kept = str(self.app.paths.data_dir)
        run = self.run_of()
        self.assertTrue(run._request_approval(self.args(f'dir "{kept}"')).get("refused"))
        self.assertIn("too long", run._request_approval(self.args("echo " + "a" * 7000))["error"])
        self.assertEqual(self.store.pending(), [])
        card = self.store.request_outside(f'dir "{kept}"', SHELL, str(self.folder), "why", run="run_lamp")
        done = self.app._run_outside(card)
        self.assertIn("it was not run", done["error"])

    # -- where it is shown and answered ----------------------------------------------------------------------------------
    def test_one_card_wherever_it_is_shown_and_answered_there(self) -> None:
        from personalized_agent.agent.work.chat_work import _run_asks
        from personalized_agent.api.routes import build_routes
        card = self.store.request_outside("echo a", SHELL, str(self.folder), "why", run="run_lamp", tried=["asked the file"])
        plan = {"approvals": [{"id": card["id"], "card": True, "status": runner.PENDING, "command": "echo a"}]}
        self.assertEqual(_run_asks("run_lamp", plan), [], "among the clicks asked already")
        routes = build_routes(self.app)
        shown = routes[("GET", "/api/action-requests")](SimpleNamespace(get=lambda *a: None, params={}))["pending"][0]
        self.assertEqual((shown["asks"]["shows"], shown["asks"]["tried"]), ("echo a", ["asked the file"]))
        given = {"run": "run_lamp", "request": card["id"], "allow": False}
        answer = routes[("POST", "/api/work/approve")](SimpleNamespace(
            get=lambda key, default=None: given.get(key, default), require=lambda key: given[key], params={}))
        self.assertEqual(answer["request"]["status"], "declined")
        notes = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('const sideRunsOne = (one) => one.kind === "run" || one.kind === "outside";', notes)


class TheClientWaitsTests(unittest.TestCase):
    def test_a_silent_tool_is_never_given_up(self) -> None:
        from personalized_agent.models.providers import claude_code_provider as provider
        self.assertEqual(provider.tool_waits(), {"MCP_TOOL_TIMEOUT": str(24 * 3600 * 1000),
                                                 "CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT": "0"})
        for name in ("claude_code_provider", "claude_live", "claude_warm"):
            source = (ROOT / "personalized_agent" / "models" / "providers" / f"{name}.py").read_text(encoding="utf-8")
            self.assertIn("env.update(tool_waits())", source)


if __name__ == "__main__":
    unittest.main()
