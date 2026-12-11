"""A THING'S DEADLINE FROM WHERE IT WAS READ, AND A QUESTION NEVER ANSWERED GIVEN A PLACE TO GO (the user, 2026-12-03).

- "代码先找候选日期 ... 要加上下文或者是哪一段什么的，方便模型做直接判断" - "都找不到就和现在一样没有截止日期": the dates near a
  deadline's word in the window, the page or the page it links to, each with its words around it and its section, given
  to the work step under its item - the model judges; none found, nothing said.
- A question never answered: its thing woken for the work step to judge - asked again on a day it chooses, as often as
  it likes, or let go and said once in the report ("模型可以无限期postpone(只要他愿意)").

Everything here is made up."""
from __future__ import annotations

import json
import unittest
import uuid
from datetime import date, datetime, timedelta, timezone

from support import TemporaryAgent

from personalized_agent.agent.things import dates_found


def _event(db, text, **data):
    ident = "event_" + uuid.uuid4().hex[:16]
    db.execute("INSERT INTO raw_events (id, event_type, source, timestamp, application, data, metadata, processed) "
               "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
               (ident, "screen.text", "screen", datetime.now(timezone.utc).isoformat(), "Firefox",
                json.dumps(dict(data, text=text, window_title="Mail"), ensure_ascii=False), "{}", 0))
    return ident


class DatesInTextTests(unittest.TestCase):

    def test_a_date_by_a_deadline_word_is_found_with_its_words(self) -> None:
        found = dates_found.in_text("Agentic Harbour Systems\nSubmission deadline\n31 March 2027\nStatus: Open\n")
        self.assertEqual([one["date"] for one in found], ["2027-03-31"])
        self.assertIn("Submission deadline / 31 March 2027 / Status: Open", found[0]["words"])

    def test_each_written_form(self) -> None:
        said = ("Applications close March 4, 2027. Reviews due 2027-05-05. 报名截止：2027年1月15日。"
                "Posters are due by June 2.")
        self.assertEqual([one["date"] for one in dates_found.in_text(said)],
                         ["2027-03-04", "2027-05-05", "2027-01-15", "06-02"])

    def test_a_date_with_no_deadline_word_near_it_is_not_one(self) -> None:
        self.assertEqual(dates_found.in_text("Posted 31 March 2027 by the harbour office. Lovely weather."), [])
        self.assertEqual(dates_found.in_text("Deadline soon. 31 February 2027"), [], "no such day")

    def test_its_section_is_named(self) -> None:
        text = "# The ferry call\nIntro words.\n\n# Important dates\nAbstracts close on 12 April 2027.\n"
        sections = [{"title": "The ferry call", "start": 0, "end": 30},
                    {"title": "Important dates", "start": 30, "end": len(text)}]
        [one] = dates_found.in_text(text, sections)
        self.assertEqual((one["date"], one["section"]), ("2027-04-12", "Important dates"))
        self.assertIn("in its section “Important dates”", dates_found.lines_of([one])[0])


class DatesOfAnItemTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.db = self.app.db
        self.item = {"text": "Lin Yue asks whether the Kelp Ferry Review special issue suits the user's harbour paper.",
                     "quote": "A good home for our harbour paper?", "type": "publication venue suggestion"}

    def test_the_whole_window_is_read_not_only_what_was_new(self) -> None:
        from personalized_agent.common.long_text import keep
        whole = ("Kelp Ferry Review - special issue on harbour systems\nSubmission deadline: 31 March 2027\n"
                 "Status: Open\n" + "More about the harbour papers we hope for. " * 60 + "\nThe end of the page.")
        full = keep(self.db, whole, source="screen")
        event = _event(self.db, "The end of the page.", full=full)
        [found] = dates_found.of_item(self.db, dict(self.item, evidence=[event]), today=date(2026, 12, 3))
        self.assertEqual(found["date"], "2027-03-31")
        self.assertIn("Kelp Ferry Review", found["words"])
        self.assertIn("whole", found["where"])

    def test_the_page_a_mail_links_to_when_it_was_opened(self) -> None:
        from personalized_agent.heartbeat.activity import web_records
        web_records.ready(self.db)
        self.db.execute("INSERT INTO web_records (id, key, site, url, kind, title, fields, text, prints, first_at, "
                        "last_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        ("wr_1", "k1", "kelpferry.example", "https://kelpferry.example/calls/harbour", "page",
                         "Harbour systems - Kelp Ferry Review", "{}",
                         "Kelp Ferry Review harbour systems issue. Submission deadline: 15 April 2027.", "[]",
                         datetime.now(timezone.utc).isoformat(), datetime.now(timezone.utc).isoformat()))
        event = _event(self.db, "A good home for our harbour paper? https://kelpferry.example/calls/harbour")
        [found] = dates_found.of_item(self.db, dict(self.item, evidence=json.dumps([event])), today=date(2026, 12, 3))
        self.assertEqual(found["date"], "2027-04-15")
        self.assertIn("links to", found["where"])

    def test_another_line_of_a_list_and_a_past_date_are_left_out(self) -> None:
        event = _event(self.db, "Gull Bakery: your 40% off ends 9 December 2026, order now.\n"
                                "Kelp Ferry Review harbour paper submissions closed 1 November 2026.")
        self.assertEqual(dates_found.of_item(self.db, dict(self.item, evidence=[event]), today=date(2026, 12, 3)), [])

    def test_none_found_nothing_said(self) -> None:
        self.assertEqual(dates_found.of_item(self.db, dict(self.item, evidence=[])), [])
        self.assertEqual(dates_found.of_item(self.db, dict(self.item, evidence=["event_gone"])), [])

    def test_the_work_step_is_given_them_under_their_item(self) -> None:
        self.app.config.set("display_language", "en")
        event = _event(self.db, "Kelp Ferry Review harbour paper special issue - submission deadline 31 March 2099.")
        ident = self.app.items.add_for_state("state_kelp", "2026-12-03T10:00:00+00:00", [dict(
            self.item, kind="asked_of_user", who=[], due="", condition="", evidence=[event])])[0]
        prompt = self.app.work_step.prompt([self.app.items.get(ident)], [], [], datetime.now(timezone.utc))
        self.assertIn("date near a deadline's word where it was read: 2099-03-31", prompt)
        from personalized_agent.agent.things.work_step import SYSTEM
        self.assertIn("DATES WHERE AN ITEM WAS READ", SYSTEM)


class NoAnswerJudgedByTheWorkStepTests(unittest.TestCase):
    """The user, 2026-12-03: "没回答就关，这个是不是应该让模型判断" - "我觉得不要代码兜底，模型可以无限期postpone(只要他愿意)":
    code wakes the thing and carries out what the work step says; it decides nothing itself."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("display_language", "en")
        self.approvals, self.things = self.app.approvals, self.app.things

    def asked(self, thing, words):
        ident = self.approvals.hold("work", "work_question", words, {
            "question": words, "work_stage": {"project": thing["id"], "todo": thing["id"], "text": thing["title"]}})
        old = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        self.approvals.db.execute("UPDATE approvals_held SET at = ? WHERE id = ?", (old, ident))
        return ident

    def said(self, kind):
        from personalized_agent.agent.reports import did_since
        return [one for one in did_since(self.approvals.db) if one["kind"] == kind]

    def answer(self, thing, **entry):
        woken = self.things.woken()
        self.app.work_step.apply({"things": [dict(entry, thing=thing["id"])]}, [], woken, [])

    def test_its_thing_woken_for_the_work_step_nothing_closed_by_code(self) -> None:
        from personalized_agent.agent.things.work_step import NO_ANSWER
        thing = self.things.add("Reply to the ferry survey", status="open")
        ident = self.asked(thing, "Should I fill in the ferry survey?")
        self.approvals._unanswered()
        got = self.things.get(thing["id"])
        self.assertEqual(got["status"], "open", "not closed by code")
        self.assertTrue(got["woken_why"].startswith(NO_ANSWER))
        self.assertIn(ident, got["woken_why"])
        row = self.approvals.db.query_one("SELECT status FROM approvals_held WHERE id = ?", (ident,))
        self.assertEqual(row["status"], "unconfirmed")
        self.assertEqual(self.said("let_go_unanswered") + self.said("set_aside"), [], "nothing said till it judges")
        prompt = self.app.work_step.prompt([], self.things.woken(), [], datetime.now(timezone.utc))
        self.assertIn(NO_ANSWER, prompt)

    def test_asked_again_on_the_day_it_chose_as_often_as_it_likes(self) -> None:
        due = (datetime.now().astimezone() + timedelta(days=60)).date().isoformat()
        thing = self.things.add("Answer Lin Yue about the Kelp Ferry Review issue", status="open", due=due)
        for n in (1, 2, 3):
            self.asked(thing, f"Should I draft a yes to Lin Yue? ({n})")
            self.approvals._unanswered()
            day = (datetime.now().astimezone() + timedelta(days=5 * n)).strftime("%Y-%m-%d 09:00")
            self.answer(thing, status="open", why="it matters - asked again later",
                        ask_again={"at_local": day, "zone": "user", "label": "Ask again later"})
            got = self.things.get(thing["id"])
            self.assertEqual((got["status"], got["waiting"]["set_aside"]), ("waiting", n))
            self.assertEqual(got["waiting"]["label"], "Ask again later")
            self.assertNotIn(thing["id"], [one["id"] for one in self.app.waiting_check.waiting()],
                             "no call looks at it meanwhile")
            let_go = []
            self.app.work_stage.ask_again = lambda todo: let_go.append(todo) or True
            self.approvals._set_aside_back()
            self.assertEqual(self.things.get(thing["id"])["status"], "waiting", "not before its day")
            self.approvals._set_aside_back(datetime.now(timezone.utc) + timedelta(days=5 * n + 1))
            got = self.things.get(thing["id"])
            self.assertEqual(got["status"], "open")
            self.assertEqual(let_go, [thing["id"]], "its question asked once more")
            self.things.taken([thing["id"]])
        told = self.said("set_aside")
        self.assertEqual(len(told), 3, "no limit on how often")
        self.assertTrue(told[0]["title"].startswith("Asked again on "))

    def test_let_go_said_once_in_the_report(self) -> None:
        thing = self.things.add("Reply to the ferry survey", status="open")
        self.asked(thing, "Should I fill in the ferry survey?")
        self.approvals._unanswered()
        self.answer(thing, status="closed", why="a survey - it does not matter")
        self.assertEqual(self.things.get(thing["id"])["status"], "closed")
        [told] = self.said("let_go_unanswered")
        self.assertEqual(told["title"], "Set aside - no answer, closed: Reply to the ferry survey")
        from personalized_agent.agent.reports import did_since
        model = self.app.notify_model
        model.did_since = lambda since: did_since(self.approvals.db, since)
        sections = model._gather("", datetime.now(timezone.utc))
        self.assertIn(told["title"], [one["title"] for one in sections["unconfirmed"]])
        self.assertNotIn(told["title"], [one["title"] for one in sections["done"]])

    def test_a_question_of_no_thing_is_unconfirmed_as_before(self) -> None:
        ident = self.approvals.hold("work", "work_question", "Paint the shed?", {"question": "Paint the shed?"})
        old = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        self.approvals.db.execute("UPDATE approvals_held SET at = ? WHERE id = ?", (old, ident))
        self.approvals._unanswered()
        self.assertEqual(len(self.said("unconfirmed")), 1)


if __name__ == "__main__":
    unittest.main()
