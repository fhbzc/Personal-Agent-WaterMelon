"""A RUN CUT OFF BY A RESTART IS TOLD AGAIN WHAT IT WAS GIVEN (the user, 2026-12-12: "为什么重启后的继续没带上我的要求" -
a request came in, the run worked on it for six minutes with the client's own tools, the application restarted, and the run
was carried on with "carry on" alone: it went back to its notes and asked its old question again). The words that began
the stretch, and what the user said while it went, are given again; the client's own tool calls are kept in the run's
record as each comes back, for the steps it is told it took. Nothing here opens a window or calls a model."""

from __future__ import annotations

import json
import threading
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from personalized_agent.agent.work import runner
from personalized_agent.agent.work.runner import (INTERRUPTED, RESTART_START, Run, WorkRuns, _cut_off_steps,
                                                  cut_off_given, restart_words)

ASKED = "THE USER ASKED IN THE CHAT:\nmake the two newitem buttons apart, each with its own light"
MEANWHILE = "and write the guide in English"
RESUME = RESTART_START + " and your run was cut off. Carry on."


def _log(*entries):
    return {"log": [dict(one, at="2026-01-02T10:00:00+00:00") for one in entries]}


class WhatTheStretchWasGivenTests(unittest.TestCase):

    def test_its_instruction_and_what_was_said_while_it_went(self) -> None:
        row = _log({"what": "ended", "status": "waiting for your answer"},
                   {"what": "continued", "phase": "work"},
                   {"what": "branch instruction", "text": ASKED},
                   {"what": "told while it went", "text": MEANWHILE})
        given = cut_off_given(row)
        self.assertTrue(given.startswith(ASKED))
        self.assertIn(MEANWHILE, given)
        words = restart_words(RESUME, row)
        self.assertTrue(words.startswith(RESUME), "the words it had, and then what it was given")
        self.assertIn("WHAT YOU WERE GIVEN WHEN THE STRETCH THAT WAS CUT OFF BEGAN", words)
        self.assertIn(ASKED, words)
        self.assertIn("WHAT THE USER SAID OF IT WHILE YOU WORKED", words)

    def test_nothing_when_its_stretch_ended_since(self) -> None:
        row = _log({"what": "branch instruction", "text": ASKED},
                   {"what": "ended", "status": "waiting for your answer"})
        self.assertEqual(cut_off_given(row), "")
        self.assertEqual(restart_words(RESUME, row), RESUME)
        self.assertEqual(restart_words(RESUME, None), RESUME)

    def test_cut_off_twice_the_first_words_again_not_the_carry_on(self) -> None:
        row = _log({"what": "branch instruction", "text": ASKED},
                   {"what": "ended", "status": INTERRUPTED, "reason": "the application closed"},
                   {"what": "continued", "phase": "work"},
                   {"what": "branch instruction", "text": restart_words(RESUME, _log(
                       {"what": "branch instruction", "text": ASKED}))})
        self.assertEqual(cut_off_given(row), ASKED)

    def test_its_first_stretch_by_its_instruction(self) -> None:
        self.assertEqual(cut_off_given(_log({"what": "instruction", "text": "build the abcitem page"})),
                         "build the abcitem page")

    def test_only_what_was_said_while_it_went(self) -> None:
        row = _log({"what": "ended", "status": "waiting for your answer"},
                   {"what": "continued", "phase": "work"},
                   {"what": "told while it went", "text": MEANWHILE})
        self.assertIn(MEANWHILE, cut_off_given(row))


class ItsWaitingCardsToldTests(unittest.TestCase):
    """The user, 2026-12-16: a run cut off 46 seconds after it asked to send three letters asked again - two cards for
    one thing; "接着跑时由代码把这个 run 还在等你的卡列给它"."""

    def test_its_cards_still_waiting_told_and_no_other(self) -> None:
        import sqlite3
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE action_requests (id TEXT, kind TEXT, what TEXT, run TEXT, status TEXT, "
                     "created_at TEXT, expires_at TEXT)")
        rows = [("areq_mine", "send", "Send the bean club update to Ada", "run_abc", "pending",
                 "2026-01-02T10:00:00+00:00", "2999-01-01T00:00:00+00:00"),
                ("areq_done", "send", "Sent before", "run_abc", "approved", "2026-01-02T09:00:00+00:00", ""),
                ("areq_gone", "send", "Ran out", "run_abc", "pending", "2026-01-01T09:00:00+00:00",
                 "2026-01-01T10:00:00+00:00"),
                ("areq_other", "send", "Another run's", "run_xyz", "pending", "2026-01-02T10:00:00+00:00", "")]
        conn.executemany("INSERT INTO action_requests VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
        db = SimpleNamespace(query=lambda sql, args=(): [dict(one) for one in conn.execute(sql, args)])
        row = dict(_log({"what": "branch instruction", "text": ASKED}), id="run_abc")
        words = restart_words(RESUME, row, db)
        self.assertIn("WHAT YOU ALREADY ASKED THE USER, STILL WAITING FOR THEIR CLICK", words)
        self.assertIn("areq_mine", words)
        self.assertIn("Send the bean club update to Ada", words)
        for gone in ("areq_done", "areq_gone", "areq_other"):
            self.assertNotIn(gone, words)
        self.assertNotIn("STILL WAITING", restart_words(RESUME, dict(row, id="run_none"), db), "none: not said")
        self.assertNotIn("STILL WAITING", restart_words(RESUME, row), "no requests to read: as before")


class BothRestartsSayItTests(unittest.TestCase):

    def test_a_work_session_carried_on_with_it(self) -> None:
        from personalized_agent.agent.work_stage.sessions import RESUME_WORDS, WorkSessions
        sent = []
        row = _log({"what": "branch instruction", "text": ASKED})
        engine = SimpleNamespace(work=SimpleNamespace(run=lambda run_id: row if run_id == "run_abc" else None),
                                 carry_on=lambda session, words, urgent: sent.append(words) or {"run": "run_abc"})
        me = SimpleNamespace(engine=engine, _save=lambda session: None, _log=lambda *a, **k: None)
        self.assertTrue(WorkSessions._resume(me, {"project": "p", "run": "run_abc"}, datetime.now(timezone.utc)))
        self.assertTrue(sent[0].startswith(RESUME_WORDS))
        self.assertIn(ASKED, sent[0])

    def test_a_chat_work_carried_on_with_it(self) -> None:
        from personalized_agent.agent.work.chat_work import ChatWork, RESUME_WORDS
        sent = []
        row = dict(_log({"what": "branch instruction", "text": ASKED}), unit_id="u1", plan={})
        work = SimpleNamespace(run=lambda run_id: row,
                               continue_run=lambda run_id, unit, instruction, **k: sent.append(instruction) or {"run": run_id})
        app = SimpleNamespace(work=work, experience=SimpleNamespace(unit=lambda ident: {"id": ident}))
        me = SimpleNamespace(app=app, _resumed={}, _resume_failed=set())
        self.assertTrue(ChatWork._resume(me, "run_abc"))
        self.assertTrue(sent[0].startswith(RESUME_WORDS))
        self.assertIn(ASKED, sent[0])


class WordsToldWhileItGoesKeptTests(unittest.TestCase):

    def test_kept_in_its_record_at_once_and_given_with_its_next_tool(self) -> None:
        noted = []
        tools = SimpleNamespace(_log_lock=threading.Lock(), incoming=[])
        me = SimpleNamespace(tools=tools, _note=lambda what, **said: noted.append((what, said)))
        self.assertTrue(Run.heard_meanwhile(me, MEANWHILE))
        self.assertEqual(tools.incoming, [MEANWHILE])
        self.assertEqual(noted, [("told while it went", {"text": MEANWHILE})])
        self.assertFalse(Run.heard_meanwhile(me, "  "))

    def test_told_through_the_run(self) -> None:
        heard = []
        run = SimpleNamespace(alive=lambda: True, heard_meanwhile=lambda words, todo=True: heard.append(words) or True)
        me = SimpleNamespace(_running={"run_abc": run})
        self.assertTrue(WorkRuns.tell(me, "run_abc", MEANWHILE))
        self.assertEqual(heard, [MEANWHILE])

    def test_its_line_in_the_live_session(self) -> None:
        shown = runner._note_as_event({"at": "x", "what": "told while it went", "text": MEANWHILE})
        self.assertEqual(shown[2], f"You said, while it worked: {MEANWHILE}")


class TheClientsOwnToolsKeptTests(unittest.TestCase):

    def test_told_as_each_comes_back(self) -> None:
        from personalized_agent.models.providers.claude_code_provider import _Stream
        told = []
        request = SimpleNamespace(unconfined=None, on_text=None, on_usage=None, on_client_call=told.append)
        stream = _Stream(request, None, 60)
        stream.line(json.dumps({"type": "assistant", "message": {"id": "m1", "usage": {"input_tokens": 1}, "content": [
            {"type": "tool_use", "id": "t1", "name": "Edit", "input": {"file_path": "C:/work/newitem.cpp"}},
            {"type": "tool_use", "id": "t2", "name": "mcp__pa__read_file", "input": {"path": "x"}}]}}))
        self.assertEqual(told, [], "not before it comes back")
        stream.line(json.dumps({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "t1", "content": "The file was updated."},
            {"type": "tool_result", "tool_use_id": "t2", "content": "the agent's own"}]}}))
        self.assertEqual(told, [{"name": "Edit", "input": {"file_path": "C:/work/newitem.cpp"},
                                 "result": "The file was updated.", "output": "The file was updated."}],
                         "the client's own alone")

    def test_kept_in_the_runs_record_and_its_cut_off_steps(self) -> None:
        saved = []
        me = SimpleNamespace(log=[], owner=SimpleNamespace(save=lambda run: saved.append(run)))
        Run._client_call(me, {"name": "Edit", "input": {"file_path": "C:/work/newitem.cpp", "new_string": "x" * 5000},
                              "result": "The file was updated."})
        self.assertEqual(len(saved), 1, "saved at once: a restart may come before the call's end")
        entry = me.log[0]
        self.assertEqual(entry["what"], "client tool")
        self.assertLessEqual(len(entry["arguments"]["new_string"]), runner.CLIENT_ARGUMENT_CHARS)
        steps = _cut_off_steps({"log": [{"what": "continued"}, *me.log], "plan": {}})
        self.assertEqual(steps["tools"], 1)
        self.assertEqual(steps["did"], ["Edit(C:/work/newitem.cpp) -> The file was updated."])

    def test_asked_by_the_work_agents_calls(self) -> None:
        source = (runner.__file__ and open(runner.__file__, encoding="utf-8").read())
        self.assertIn("on_client_call=self._client_call if specs else None,", source)


class TheReferencesCrossInSightTests(unittest.TestCase):
    """The user, 2026-12-12: "这个chat about this 我选了之后就没办法关掉reference了" - a long title pushed its x out."""

    def test_its_title_shrinks_and_its_cross_stays(self) -> None:
        from pathlib import Path
        css = (Path(runner.__file__).parents[2] / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".side-replying-title { min-width: 0; }", css)
        self.assertIn(".side-replying > #side-replying-off { flex: none; }", css)


if __name__ == "__main__":
    unittest.main()
