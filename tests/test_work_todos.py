"""A WORK'S TO-DO LIST, SHOWN AS ITS STATUS (the user, 2026-12-12: "能不能维持一个状态栏，让我知道他现在在做什么，还有什么to do"
- "好"): the work keeps its list with update_todos; it is kept apart from the run's record and never given back to it;
what the user hands it meanwhile is on the list till its next one. Everything here is made up."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401

from personalized_agent.agent.work import chat_work, runner, tools as work_tools
from personalized_agent.agent.work.runner import Run, _told_gist, todos_view

NOTES = Path(runner.__file__).resolve().parents[2] / "api" / "web" / "notes.js"


class TheToolTests(unittest.TestCase):
    def test_the_whole_list_kept_as_given(self) -> None:
        kept = []
        me = SimpleNamespace(keep_todos=kept.append)
        said = work_tools.WorkTools.update_todos_now(me, {"todos": [
            {"text": "  Map the   abcitem hall ", "status": "completed"},
            {"text": "Photos with a small map", "status": "in_progress"},
            {"text": "Light in the card", "status": "pending", "why": "waits for your answer"},
            {"text": "", "status": "pending"},
            {"text": "Old idea", "status": "maybe"}]})
        self.assertEqual(said["kept"], 4)
        self.assertEqual(kept[0], [
            {"text": "Map the abcitem hall", "status": "completed"},
            {"text": "Photos with a small map", "status": "in_progress"},
            {"text": "Light in the card", "status": "pending", "why": "waits for your answer"},
            {"text": "Old idea", "status": "pending"}])

    def test_not_a_list_said(self) -> None:
        me = SimpleNamespace(keep_todos=None)
        self.assertIn("error", work_tools.WorkTools.update_todos_now(me, {"todos": "do it"}))

    def test_offered_to_the_work(self) -> None:
        source = Path(work_tools.__file__).read_text(encoding="utf-8")
        self.assertIn('ToolSpec("update_todos", UPDATE_TODOS, UPDATE_TODOS_SCHEMA)', source)
        self.assertIn('"update_todos": self.update_todos_now', source)
        self.assertIn("it changes nothing of your work", work_tools.UPDATE_TODOS)


class KeptApartTests(unittest.TestCase):
    def test_not_in_its_record_nor_counted(self) -> None:
        me = SimpleNamespace(log=[], _worker_tools=0)
        Run._tool_used(me, "update_todos", {"arguments": {"todos": []}, "result": {"kept": 0}})
        self.assertEqual((me.log, me._worker_tools), ([], 0))

    def test_kept_in_its_plan_and_saved(self) -> None:
        saved = []
        me = SimpleNamespace(plan={}, owner=SimpleNamespace(save=saved.append))
        Run._keep_todos(me, [{"text": "Photos with a small map", "status": "in_progress"}])
        self.assertEqual(me.plan["todos_live"]["items"], [{"text": "Photos with a small map", "status": "in_progress"}])
        self.assertEqual(saved, [me])

    def test_wired_for_every_run(self) -> None:
        source = Path(runner.__file__).read_text(encoding="utf-8")
        self.assertIn("self.tools.keep_todos = self._keep_todos", source)


class HandedMeanwhileTests(unittest.TestCase):
    def test_its_line_without_its_heading(self) -> None:
        self.assertEqual(_told_gist("THE USER ASKED IN THE CHAT:\n用户 16:14 新需求：每张照片旁边加小地图\n\n做法"),
                         "用户 16:14 新需求：每张照片旁边加小地图")
        self.assertEqual(_told_gist("The user asked at 14:47 for a card"), "The user asked at 14:47 for a card")

    def test_on_the_list_till_its_next_one(self) -> None:
        notes = []
        me = SimpleNamespace(plan={"todos_live": {"at": "2026-12-12T22:00:00+00:00", "items": [
                                 {"text": "Route fix", "status": "in_progress"}]}},
                             tools=SimpleNamespace(_log_lock=threading.Lock(), incoming=[]),
                             _note=lambda what, **said: notes.append(what))
        with mock.patch.object(runner, "_now", return_value="2026-12-12T22:14:39+00:00"):
            self.assertTrue(Run.heard_meanwhile(me, "THE USER ASKED IN THE CHAT:\nA small map beside each photo"))
        self.assertEqual(notes, ["told while it went"], "its record as before")
        view = todos_view(me.plan)
        self.assertEqual([one["text"] for one in view["told"]], ["A small map beside each photo"])
        me.plan["todos_live"] = {"at": "2026-12-12T22:20:00+00:00", "items": [
            {"text": "A small map beside each photo", "status": "pending"}]}
        self.assertEqual(todos_view(me.plan)["told"], [], "on its own list since")
        self.assertIsNone(todos_view({}))

    def test_a_cards_answer_never_on_the_list(self) -> None:
        """The user, 2026-12-16: a declined card stood as a to-do after the letters went - "只有你在聊天里交给它的话才进 To
        do"."""
        me = SimpleNamespace(plan={}, tools=SimpleNamespace(_log_lock=threading.Lock(), incoming=[]),
                             _note=lambda what, **said: None)
        said = "YOU ASKED THE USER: Send the bean club notes\nTHEY DECLINED IT (request areq_x)."
        self.assertTrue(Run.heard_meanwhile(me, said, todo=False))
        self.assertEqual(me.tools.incoming, [said], "given to it as before")
        self.assertIsNone(todos_view(me.plan))
        told = []
        app = SimpleNamespace(work=SimpleNamespace(run_going=lambda run: True),
                              tell_running_work=lambda run, words, title="", todo=True: told.append(todo) or True)
        from personalized_agent.app import AgentApplication
        self.assertEqual(AgentApplication.continue_work(app, "run_a", said, "Bean club"), "going")
        self.assertEqual(told, [False], "a card's answer to a run going: not a to-do")
        from personalized_agent.agent.work.child import ChildRun
        sent = []
        child = SimpleNamespace(_tell=lambda what, **order: sent.append(order) or True)
        ChildRun.tell_words(child, said, False)
        self.assertIs(sent[0]["todo"], False)


class InThePanelTests(unittest.TestCase):
    def test_carried_to_the_page(self) -> None:
        source = Path(chat_work.__file__).read_text(encoding="utf-8")
        self.assertIn('out["todos"] = live.get("todos")', source)
        source = Path(runner.__file__).read_text(encoding="utf-8")
        self.assertEqual(source.count('"todos": todos_view(plan)'), 2, "running, and read back after")

    @unittest.skipUnless(shutil.which("node"), "node is not here")
    def test_drawn_as_the_cli_draws_its_todos(self) -> None:
        text = NOTES.read_text(encoding="utf-8")
        marks = re.search(r"const SIDE_TODO_MARK = .*?;\n", text).group(0)
        body = re.search(r"function sideTaskTodosHtml\(todos\) \{.*?\n\}", text, re.S).group(0)
        body += re.search(r"function sideTaskAskWhen\(at\) \{.*?\n\}", text, re.S).group(0)
        script = ("const escapeHtml = (s) => String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');"
                  "const sideWords = (s) => s;" + marks + body
                  + "process.stdout.write(sideTaskTodosHtml(JSON.parse(process.argv[1])));")
        todos = {"items": [{"text": "Route <fix>", "status": "completed"},
                           {"text": "Photos", "status": "in_progress"},
                           {"text": "Card", "status": "dropped", "why": "not needed"}],
                 "told": [{"at": "2026-12-12T22:26:19+00:00", "text": "Light on the card"}]}
        html = subprocess.run(["node", "-e", script, json.dumps(todos)], capture_output=True, text=True,
                              encoding="utf-8", timeout=60, check=True).stdout
        self.assertIn("2 left", html)
        self.assertIn('side-todo-completed"><span class="side-todo-mark">☒</span><span class="side-todo-text">Route &lt;fix&gt;', html)
        self.assertIn('side-todo-in_progress"><span class="side-todo-mark">◐', html)
        self.assertIn("- not needed", html)
        self.assertIn("Light on the card", html)
        self.assertEqual(subprocess.run(["node", "-e", script, "null"], capture_output=True, text=True,
                                        encoding="utf-8", timeout=60, check=True).stdout, "")


class AskedWhenTests(unittest.TestCase):
    """The user, 2026-12-12: "这个卡也要写最近一次更新或者提出是什么时候"."""

    def test_a_question_said_again_keeps_when(self) -> None:
        agent = support.TemporaryAgent()
        self.addCleanup(agent.cleanup)
        app = agent.app
        app.approvals.carriers["work_question"] = lambda *a, **k: None
        thing = app.things.add("Set up the abcitem lantern parade route", status="open")
        app.work.run = lambda ident: {"id": "run_parade", "unit_id": "work_parade",
                                      "plan": {"work_stage": {"project": thing["id"]}}} if ident == "run_parade" else None
        app.ask_from_work("run_parade", "Is the parade to start at the north gate?", "the route begins there",
                          choices=["Yes", "No"])
        [one] = app.work_questions("run_parade", "work_parade")
        self.assertTrue(one["at"])
        self.assertEqual(one["updated_at"], "")
        app.approvals.asked_again(one["id"], "Is the parade to start at the north gate, or the harbour?")
        [again] = app.work_questions("run_parade", "work_parade")
        self.assertTrue(again["updated_at"])
        self.assertEqual(again["at"], one["at"], "first asked: as it was")

    def test_carried_and_drawn(self) -> None:
        source = Path(chat_work.__file__).read_text(encoding="utf-8")
        self.assertIn('"asked_at": str(one.get("at") or ""), "updated_at": str(one.get("updated_at") or "")', source)
        self.assertIn('"first_at": str(one.get("created_at") or "")', source)

    @unittest.skipUnless(shutil.which("node"), "node is not here")
    def test_beside_its_number(self) -> None:
        text = NOTES.read_text(encoding="utf-8")
        body = "".join(re.search(rf"function {name}\(.*?\n\}}", text, re.S).group(0)
                       for name in ("sideTaskAskWhen", "sideTaskAskWhenHtml"))
        script = ("const escapeHtml = (s) => String(s); const sideWords = (s) => s;" + body
                  + "process.stdout.write(JSON.parse(process.argv[1]).map(sideTaskAskWhenHtml).join('|'));")
        asks = [{"asked_at": "2020-01-05T18:35:00"}, {"asked_at": "2020-01-05T18:35:00", "updated_at": "2020-01-05T19:10:00"},
                {"first_at": "2020-01-05T18:00:00", "asked_at": "2020-01-05T18:40:00"}, {}]
        out = subprocess.run(["node", "-e", script, json.dumps(asks)], capture_output=True, text=True,
                             encoding="utf-8", timeout=60, check=True).stdout.split("|")
        self.assertIn("asked 1-05 18:35", out[0])
        self.assertIn("asked 1-05 18:35 · updated 1-05 19:10", out[1])
        self.assertIn("asked 1-05 18:00 · updated 1-05 18:40", out[2])
        self.assertEqual(out[3], "")


if __name__ == "__main__":
    unittest.main()
