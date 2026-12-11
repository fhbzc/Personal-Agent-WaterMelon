"""A WORK PAUSED FOR THE USER'S ANSWER, IN THE APPROVALS PANEL AS "WAITING FOR YOU" (the user, 2026-11-24: "在等我回答的
工作要放到approval panel里（变成waiting for you)"). A run in WAITING_ANSWER (agent/work/runner.py) has its open question
listed by GET /api/action-requests under "waiting" - one entry per request - with the work's name, the question, its
choices, its run to open; the unanswered path ("unanswered = weak no", agent/approvals.py `_unanswered`) never lets it go
as unconfirmed while its run is paused; answering it there resumes the run, "Not needed" resumes it told it is not
needed. A question whose run is not paused goes the way it always went. Everything here is made up."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent
from test_work_pause_for_answer import ASK, DONE_TURN, LOOK, QUESTION, _Case, _Session

from personalized_agent.agent.approvals import PAUSED_STATE
from personalized_agent.agent.work.runner import DONE, WAITING_ANSWER

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"
ASKED = "Which tide table should the survey use - the spring one or the neap one?"


class _Request(dict):
    params: dict = {}

    def require(self, key):
        return self[key]


def _now(hours_ago: float = 0.0) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat(timespec="seconds")


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("display_language", "en")
        self.db = self.app.db

    def run_row(self, ident: str, status: str = WAITING_ANSWER, plan: dict = None, name: str = "Harbour survey") -> str:
        self.app.work.db.execute(
            "INSERT INTO work_runs (id, unit_id, unit_name, folder, status, instruction, plan, started_at, updated_at) "
            "VALUES (?, ?, ?, '', ?, 'survey the harbour', ?, ?, ?)",
            (ident, "unit_harbour", name, status, json.dumps(plan or {}), _now(1), _now(0.5)))
        return ident

    def ask(self, run_id: str, question: str = ASKED, choices=("Spring", "Neap"), **more) -> str:
        payload = dict({"run": run_id, "question": question, "why": "the survey needs one table",
                        "title": "Harbour survey", "choices": list(choices), "unit": "unit_harbour"}, **more)
        return self.app.approvals.hold("work", "work_question", question[:300], payload, why="the survey needs one table")

    def listed(self) -> dict:
        from personalized_agent.api.routes import build_routes
        return build_routes(self.app)[("GET", "/api/action-requests")](_Request())

    def age(self, hours: float = 30) -> None:
        self.db.execute("UPDATE approvals_held SET at = ?", (_now(hours),))

    def status(self, ident: str) -> str:
        return self.db.query_one("SELECT status FROM approvals_held WHERE id = ?", (ident,))["status"]


class InThePanelTests(_Base):
    def test_a_paused_runs_question_is_listed_under_waiting(self) -> None:
        run_id = self.run_row("run_paused")
        ident = self.ask(run_id)
        said = self.listed()
        self.assertEqual(len(said["waiting"]), 1)
        one = said["waiting"][0]
        self.assertEqual(one["key"], f"held:{ident}")
        self.assertEqual((one["question"], one["choices"], one["work"], one["run"]),
                         (ASKED, ["Spring", "Neap"], "Harbour survey", run_id))
        self.assertTrue(one["paused"])
        self.assertEqual(said["count"], 1, "the tab's count has it")
        # Said so wherever it is shown: the report's waiting part reads approvals.items().
        item = next(one for one in self.app.approvals.items() if one["key"] == f"held:{ident}")
        self.assertEqual((item["paused"], item["state"], item["run"]), (True, PAUSED_STATE, run_id))

    def test_a_question_its_pause_names_from_another_run_of_the_work(self) -> None:
        ident = self.ask("run_earlier")
        self.run_row("run_paused", plan={"waiting_on": [ident]})
        self.assertEqual([one["id"] for one in self.app.approvals.waiting_works()], [ident])

    def test_questions_of_one_request_are_one_entry(self) -> None:
        run_id = self.run_row("run_paused")
        first = self.ask(run_id, "Download tide-table.pdf, then press Downloaded.", choices=("Downloaded",))
        self.db.execute("UPDATE approvals_held SET at = ? WHERE id = ?", (_now(2), first))
        newer = self.ask(run_id, "Press Downloaded once tide-table.pdf is saved.", choices=("Downloaded",), group=first)
        waiting = self.app.approvals.waiting_works()
        self.assertEqual(len(waiting), 1)
        self.assertEqual(waiting[0]["ids"], [first, newer])
        self.assertEqual(waiting[0]["key"], f"held:{newer}", "the newest words; answering it closes the other")
        self.assertEqual(waiting[0]["question"], "Press Downloaded once tide-table.pdf is saved.")

    def test_a_run_not_paused_or_removed_is_not_listed(self) -> None:
        self.ask(self.run_row("run_done", status=DONE))
        self.ask(self.run_row("run_removed", plan={"hidden": True}), "Which pier first - north or south?")
        self.assertEqual(self.listed()["waiting"], [])
        self.assertTrue(all(not one.get("paused") for one in self.app.approvals.items()))

    def test_the_tabs_look_changes_when_a_run_pauses(self) -> None:
        before = self.app.approvals.waiting_works_look()
        self.ask(self.run_row("run_paused"))
        self.assertNotEqual(self.app.approvals.waiting_works_look(), before)


class NeverUnconfirmedWhilePausedTests(_Base):
    def test_the_unanswered_path_leaves_it_waiting(self) -> None:
        ident = self.ask(self.run_row("run_paused"))
        self.age()
        self.app.approvals._unanswered()
        self.assertEqual(self.status(ident), "open", "not 未确认 while its work is paused for it")
        self.assertEqual([one["id"] for one in self.app.approvals.waiting_works()], [ident])
        self.assertEqual(self.app.approvals.unconfirmed(), [])
        # nor let go of by its time passing
        self.db.execute("UPDATE approvals_held SET due = '2020-01-01 10:00' WHERE id = ?", (ident,))
        self.app.approvals._past_held()
        self.assertEqual(self.status(ident), "open")

    def test_not_asked_again_beyond_the_rule(self) -> None:
        ident = self.ask(self.run_row("run_paused"))
        self.age()
        at = self.db.query_one("SELECT at FROM approvals_held WHERE id = ?", (ident,))["at"]
        self.app.approvals._unanswered()
        self.assertEqual(self.db.query_one("SELECT at FROM approvals_held WHERE id = ?", (ident,))["at"], at,
                         "no time of its own: not made new for another report - only kept waiting")

    def test_a_run_not_paused_keeps_todays_way(self) -> None:
        ident = self.ask(self.run_row("run_done", status=DONE))
        self.age()
        self.app.approvals._unanswered()
        self.assertEqual(self.status(ident), "unconfirmed")

    def test_once_its_run_goes_on_it_goes_the_usual_way(self) -> None:
        ident = self.ask(self.run_row("run_paused"))
        self.app.work.db.execute("UPDATE work_runs SET status = ? WHERE id = ?", (DONE, "run_paused"))
        self.age()
        self.app.approvals._unanswered()
        self.assertEqual(self.status(ident), "unconfirmed")


class AnsweredFromThePanelTests(_Base):
    def decide(self, body: dict) -> dict:
        from personalized_agent.api.routes import build_routes
        return build_routes(self.app)[("POST", "/api/approvals/decide")](_Request(body))

    def test_not_needed_resumes_it_told_it_is_not_needed(self) -> None:
        run_id = self.run_row("run_paused")
        ident = self.ask(run_id)
        told = []
        with mock.patch.object(self.app, "_resume_paused_run", side_effect=lambda run, said: told.append((run, said)) or True):
            self.assertTrue(self.decide({"key": f"held:{ident}", "yes": False})["done"])
        self.assertEqual(self.status(ident), "declined")
        self.assertEqual(told[0][0], run_id)
        self.assertIn("THEY SKIPPED IT - NOT NEEDED", told[0][1])
        self.assertEqual(self.app.approvals.waiting_works(), [])

    def test_a_choice_pressed_resumes_it_with_the_answer(self) -> None:
        run_id = self.run_row("run_paused")
        ident = self.ask(run_id)
        told = []
        with mock.patch.object(self.app, "_resume_paused_run", side_effect=lambda run, said: told.append((run, said)) or True):
            self.assertTrue(self.decide({"key": f"held:{ident}", "yes": True, "text": "Neap"})["done"])
        self.assertEqual(told, [(run_id, f"YOU ASKED THE USER: {ASKED}\nTHEY ANSWERED: Neap")])
        self.assertEqual(self.listed()["waiting"], [])


class TheRealRunTests(_Case):
    """A run that truly paused: in the panel, answered there, and gone on - the same run."""

    def test_paused_listed_answered_from_the_panel_and_gone_on(self) -> None:
        from personalized_agent.api.routes import build_routes
        model = _Session([([ASK], {}), ([LOOK], {})], resumed=DONE_TURN)
        run_id = self.start(model)
        self.assertEqual(self.ended(run_id)["status"], WAITING_ANSWER)
        routes = build_routes(self.app)
        waiting = routes[("GET", "/api/action-requests")](_Request())["waiting"]
        self.assertEqual([(one["run"], one["question"]) for one in waiting], [(run_id, QUESTION)])
        self.assertEqual(waiting[0]["choices"], ["Downloaded", "Later"])
        said = routes[("POST", "/api/approvals/decide")](_Request({"key": waiting[0]["key"], "yes": True,
                                                                   "text": "Downloaded"}))
        self.assertTrue(said["done"], said)
        self.assertEqual(self.ended(run_id, sessions=2)["status"], DONE)
        self.assertEqual(routes[("GET", "/api/action-requests")](_Request())["waiting"], [])


class ThePanelPageTests(unittest.TestCase):
    def test_its_entry_its_buttons_and_its_words(self) -> None:
        script = (WEB / "notes.js").read_text(encoding="utf-8")
        for words in ("function sideWaitingHtml(one)", "data-waiting-skip", 'api.post("/api/approvals/decide", { key, ...body })',
                      "sideSameAsHtml(one.same_as_answered", 'data-action-open="${escapeHtml(one.run)}"',
                      "sideActions.waiting = Array.isArray(said.waiting) ? said.waiting : [];",
                      "sideActions.waiting.filter((one) => !sideActions.answered.has(one.key)).length",
                      '"Work paused - waiting for your answer"',
                      # "Chat about this" (2026-11-28): no box of its own
                      'sideChatAboutHtml({ kind: "waiting", key: String(one.key || "")'):
            self.assertIn(words, script)
        self.assertEqual(script.count("function sideWaitingHtml("), 1)
        table = json.loads((WEB / "lang" / "zh.json").read_text(encoding="utf-8"))
        for words in ("Work paused - waiting for your answer", "Waiting for you", "Not needed", "Your answer", "Work:",
                      "Asked", "The work's logs"):
            self.assertIn(words, table)


if __name__ == "__main__":
    unittest.main()
