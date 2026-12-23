"""The report's asks (the user, 2026-11-22): what was done looked for further back than the thing; every unanswered
ask a weak no - an important one asked at most twice more, then "unconfirmed" and never asked again; each event in the chat with where it came from and what the agent made for it.
Everything here is made up.

THE DAY'S PLAN'S PARTS WENT WITH IT (the user, 2026-11-23: "好的" to deleting the old daily agenda): its checks
(agent/checks.py), its things to approve unanswered, its finished work done again."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.agent.reports import did_since
from personalized_agent.heartbeat.core import related


def _iso(delta_days: float = 0.0) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=delta_days)).isoformat()


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.db = self.app.db

    def state(self, ident: str, title: str, days_ago: float) -> None:
        at = _iso(-days_ago)
        self.db.execute("INSERT INTO states (id, title, detail, status, about, source, created_at, updated_at) "
                        "VALUES (?, ?, '', 'open', 'user', 'screen', ?, ?)", (ident, title, at, at))


class FurtherBackTests(_Base):
    def test_the_records_holding_most_of_its_words_first_not_merely_the_newest(self) -> None:
        self.state("st_old", "Submitted the lighthouse keepers' rota in Tidewatch, the rota confirmation shown", 20)
        for n in range(12):
            self.state(f"st_new{n}", f"Read the tidewatch news {n}", 1)
        found = related.earlier(self.db, ["lighthouse keepers' rota", "Tidewatch", "rota confirmation"],
                                since=_iso(-60)[:19], most=3)
        self.assertEqual(found[0]["id"], "st_old")


class UnansweredTests(_Base):
    def _age(self, hours: float = 30) -> None:
        self.db.execute("UPDATE approvals_held SET at = ?", ((datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(),))

    def test_unanswered_a_weak_no_unconfirmed_never_asked_again(self) -> None:
        self.app.approvals.hold("trigger", "add_a_calendar_reminder", "Evening call reminder", {})
        self._age()
        self.app.approvals._unanswered()
        self.assertEqual([one for one in self.app.approvals.items() if one["source"] == "held"], [])
        self.assertEqual(self.app.approvals.unconfirmed()[0]["title"], "Evening call reminder")
        self.assertTrue([one for one in did_since(self.db, "") if one["kind"] == "unconfirmed"])

    def test_an_important_one_asked_twice_more_then_unconfirmed(self) -> None:
        self.app.approvals.hold("trigger", "add_a_calendar_reminder", "File the harbour permit", {},
                                due="2020-01-01 10:00")
        for _ in range(2):
            self._age()
            self.app.approvals._unanswered()
            self.assertEqual(len([one for one in self.app.approvals.items() if one["source"] == "held"]), 1,
                             "asked again")
        self._age()
        self.app.approvals._unanswered()
        self.assertEqual([one for one in self.app.approvals.items() if one["source"] == "held"], [])
        self.assertEqual(len(self.app.approvals.unconfirmed()), 1)

    def test_the_plans_held_kinds_are_left_as_they_are(self) -> None:
        self.app.approvals.hold("check", "check_happened", "Did it happen? Evening call", {"item": "agenda_abc123"})
        self._age()
        self.app.approvals._unanswered()
        self.assertEqual(self.app.approvals.unconfirmed(), [], "nothing carries it out - not read, not settled")


class NotBeforeItsDeadlineTests(_Base):
    def test_waiting_for_an_answer_before_the_deadline_is_not_no_answer(self) -> None:
        later = (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d %H:%M")
        self.app.approvals.hold("trigger", "add_a_calendar_reminder", "Book the harbour hall", {}, due=later)
        self.db.execute("UPDATE approvals_held SET at = ?", ((datetime.now(timezone.utc) - timedelta(days=2)).isoformat(),))
        self.app.approvals._unanswered()
        self.assertEqual(len([one for one in self.app.approvals.items() if one["source"] == "held"]), 1)


class QuickInTheChatTests(unittest.TestCase):
    def test_each_task_its_quick_answers_and_the_reactions_gone(self) -> None:
        from pathlib import Path as _P
        web = _P(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"
        notes = (web / "notes.js").read_text(encoding="utf-8")
        self.assertIn('data-side-answer="${escapeHtml(how)}"', notes)
        self.assertIn('"/api/report/event/answer"', notes)
        self.assertIn("Open what it handed you", notes)
        self.assertNotIn("sideReact", notes, "the emoji and the thumbs, taken out whole (2026-12-17)")
        self.assertIn('${sideReportWhole(row) ? "" : sideCardQuickHtml(row, kind)}', notes)
        # Words only said are gone (the user, 2026-12-13: "这些的快速回复是不是都没用了").
        self.assertNotIn("const SIDE_QUICK", notes)
        from personalized_agent.agent import reports
        import inspect
        self.assertIn('extras["asks"]', inspect.getsource(reports.Report._chat_groups))


class TheWorkApprovesOrDeclinesTests(_Base):
    """The user, 2026-11-27: "要给work approve和拒绝request的工具" - "每次拒掉要填写理由" - "work自己判断也可以批" - "只限被扣的
    提醒/日程/待办"."""

    def setUp(self) -> None:
        super().setUp()
        from personalized_agent.agent.work.tools import WorkTools
        self.carried = []
        self.app.approvals.carriers["add_a_calendar_reminder"] = lambda payload: self.carried.append(payload)
        self.held = self.app.approvals.hold("trigger", "add_a_calendar_reminder", "Harbour walk: remind at 17:15",
                                            {"args": {"at_local": "2099-01-01 17:15"}}, why="held by its review")
        self.tools = WorkTools(self.app.runtime)
        self.tools.approvals_queue = self.app.approvals

    def status(self, ident):
        return self.db.query_one("SELECT status, why FROM approvals_held WHERE id = ?", (ident,))

    def test_offered_only_where_the_queue_is(self) -> None:
        from personalized_agent.agent.work.tools import WorkTools
        names = {one.name for one in self.tools.specs()}
        self.assertTrue({"approvals_waiting", "approval_decide"} <= names)
        self.assertFalse({"approvals_waiting", "approval_decide"} & {one.name for one in WorkTools(self.app.runtime).specs()})
        self.assertIs(self.app.work.approvals_queue, self.app.approvals, "a run of the user's work is given it")

    def test_declined_with_its_reason_kept_and_reported(self) -> None:
        listed = self.tools.call("approvals_waiting", {})["waiting"]
        self.assertEqual([one["id"] for one in listed], [self.held])
        said = self.tools.call("approval_decide", {"id": self.held, "decision": "decline",
                                                   "reason": "The 17:35 reminder for the same walk is set already."})
        self.assertTrue(said.get("done"), said)
        row = self.status(self.held)
        self.assertEqual(row["status"], "declined")
        self.assertIn("The 17:35 reminder for the same walk is set already.", row["why"])
        self.assertEqual(self.carried, [])
        [kept] = [one for one in did_since(self.db) if one["kind"] == "declined_by_agent"]
        self.assertEqual(kept["ref"], self.held)

    def reviewed(self, ok: bool, why: str = ""):
        """The outside review stood in for: its verdict, and what it was given."""
        given = []

        def review(app, what, actions, outside, known=None, task="", about="", **_):
            given.append({"what": what, "actions": actions, "outside": outside, "known": known, "task": task,
                          "about": about})
            return {"ok": ok, "read": True, "block": [], "changes": [], "why": why}
        return mock.patch("personalized_agent.agent.outside_review.review", side_effect=review), given

    def test_approved_after_its_review_carries_it_out(self) -> None:
        patch, given = self.reviewed(True)
        with patch:
            said = self.tools.call("approval_decide", {"id": self.held, "decision": "approve",
                                                       "reason": "The walk is today and nothing else reminds of it.",
                                                       "evidence": "the user: \"yes, remind me\" (chat, 10:02)"})
        self.assertTrue(said.get("done"), said)
        self.assertEqual(len(self.carried), 1)
        self.assertEqual(self.status(self.held)["status"], "approved")
        [one] = given
        self.assertEqual((one["task"], one["about"]), ("approval_by_agent", self.held))
        self.assertIn("held by its review", one["known"]["why_it_was_held"], "why it was held, to be answered")
        self.assertIn("on_the_calendar_near_its_time", one["known"])
        self.assertIn("yes, remind me", one["outside"]["the_agents_evidence"])
        self.assertEqual(one["actions"][0]["the_agents_reason_to_approve"],
                         "The walk is today and nothing else reminds of it.")

    def test_not_let_through_it_stays_for_the_user_and_is_not_tried_again(self) -> None:
        patch, given = self.reviewed(False, "The reason says the user asked, and no words of theirs say so.")
        with patch:
            said = self.tools.call("approval_decide", {"id": self.held, "decision": "approve",
                                                       "reason": "The user asked for this reminder."})
        self.assertIn("error", said)
        row = self.status(self.held)
        self.assertEqual(row["status"], "open", "the user's to decide")
        self.assertIn("no words of theirs say so", row["why"], "what the review said, kept for the user")
        self.assertEqual(self.carried, [])
        # ITS REVIEW KEPT, AS outside_review._keep KEEPS IT (stood in for above).
        from personalized_agent.agent.outside_review import SCHEMA
        with self.db.write() as conn:
            conn.executescript(SCHEMA)
        self.db.execute("INSERT INTO outside_reviews (id, at, task, about, round, actions, verdict) "
                        "VALUES ('rv_t', '2026-11-27', 'approval_by_agent', ?, 1, '[]', '{\"ok\": false}')",
                        (self.held,))
        patch, given = self.reviewed(True)
        with patch:
            again = self.tools.call("approval_decide", {"id": self.held, "decision": "approve",
                                                        "reason": "Another reason, the same reminder."})
        self.assertIn("error", again)
        self.assertEqual(given, [], "not reviewed again: refused once, the user's now")
        self.assertEqual(self.status(self.held)["status"], "open")

    def test_a_decline_is_not_reviewed(self) -> None:
        patch, given = self.reviewed(False)
        with patch:
            said = self.tools.call("approval_decide", {"id": self.held, "decision": "decline",
                                                       "reason": "Its time passed yesterday, never answered."})
        self.assertTrue(said.get("done"), said)
        self.assertEqual(given, [])

    def test_never_without_a_reason(self) -> None:
        said = self.tools.call("approval_decide", {"id": self.held, "decision": "decline", "reason": ""})
        self.assertIn("error", said)
        self.assertEqual(self.status(self.held)["status"], "open")

    def test_never_what_only_the_user_may_answer(self) -> None:
        invitation = self.app.approvals.hold("society", "society_invitation", "Dinner at the harbour", {})
        question = self.app.approvals.hold("work", "work_question", "Which colour?", {"question": "Which colour?"})
        for ident in (invitation, question):
            said = self.tools.call("approval_decide", {"id": ident, "decision": "approve",
                                                       "reason": "It looks right to the work."})
            self.assertIn("error", said)
            self.assertEqual(self.status(ident)["status"], "open")
        self.assertEqual([one["id"] for one in self.tools.call("approvals_waiting", {})["waiting"]], [self.held])


class InTheChatTests(_Base):
    def test_where_it_came_from_and_what_was_made_shown_with_it(self) -> None:
        held = self.app.approvals.hold("trigger", "add_a_calendar_reminder", "Chat with Tess next week", {},
                                       why="On WeChat Tess said this week is full.")
        run = {"ended_at": "2026-11-12T00:04:05", "plan": {"handed": [
            {"kind": "message", "title": "WeChat to Tess: three times", "to": "Tess", "text": "Friday or Monday 10:00?"}]}}
        with mock.patch.object(self.app.work, "run", return_value=run):
            extras = self.app.reports._event_extras({"items": [{"key": f"approve:held:{held}"},
                                                               {"key": "approve:work:run_tess|q1"}]})
        self.assertEqual(extras["context"], "On WeChat Tess said this week is full.")
        self.assertEqual(extras["made"][0]["text"], "Friday or Monday 10:00?")
        self.assertEqual(extras["made"][0]["made"], "2026-11-12")


if __name__ == "__main__":
    unittest.main()
