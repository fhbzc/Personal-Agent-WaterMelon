"""EVERY CARD OF A THING ENDS WITH IT (the user, 2026-12-08: a work's question card named its work "work_..." where the
rest named the thing, and once the user answered on the thing's Work card and it was closed, the question's card and two
more saying "waiting for your answer" still asked - "记事情就可以了", "只有一个收卡的地方 ... 也可以的", "同一个问题只问一次
... 可以的"). A question records its thing; the thing done or closed ends its questions and every card still asking
about it; a run's report that only waits for the answer to its own question, asked on a card already, is not told
again. Everything here is made up."""

from __future__ import annotations

import json
import unittest

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.agent.approvals import WITH_ITS_THING
from personalized_agent.agent.work.runner import WAITING_ANSWER


class _Case(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("display_language", "en")
        self.carried = []
        self.app.approvals.carriers["work_question"] = self.carried.append
        self.thing = self.app.things.add("Fill in the harbour festival volunteer form", status="open")
        self.runs = {"run_form": {"id": "run_form", "unit_id": "work_harbour",
                                  "plan": {"work_stage": {"project": self.thing["id"]}}}}
        self.app.work.run = lambda ident: self.runs.get(ident)

    def held(self, ident):
        row = self.app.db.query_one("SELECT * FROM approvals_held WHERE id = ?", (ident,))
        return dict(row, payload=json.loads(row["payload"] or "{}")) if row else None

    def cards(self, ident):
        return [self.app.notifications.get(row["id"]) for row in self.app.db.query(
            "SELECT id FROM notifications WHERE dedupe_key = ? ORDER BY created_at", (f"work-question:{ident}",))]

    def ask(self, run="run_form"):
        return self.app.ask_from_work(run, "Did you send the form with No for the boat shift?",
                                      "the form is to be checked", choices=["Yes, sent", "Not yet"])


class QuestionsRecordTheirThingTests(_Case):
    def test_a_question_of_a_run_records_the_thing_its_plan_is_for(self) -> None:
        ident = self.ask()
        self.assertEqual(self.held(ident)["payload"].get("thing"), self.thing["id"])
        [card] = self.cards(ident)
        self.assertEqual(card["metadata"].get("thing"), self.thing["id"])

    def test_a_card_of_its_run_alone_is_of_that_thing(self) -> None:
        thing = self.app.chat_work._thing_of({"project": "work_harbour", "run": "run_form"})
        self.assertEqual((thing or {}).get("id"), self.thing["id"])

    def test_no_plan_no_thing(self) -> None:
        self.assertEqual(self.app._thing_of_ask({"plan": {}}), "")
        self.assertEqual(self.app._thing_of_ask({}, {"project": "work_x"}), "")


class OnePlaceEndsTheCardsTests(_Case):
    def test_the_thing_closed_ends_its_question_and_its_card(self) -> None:
        ident = self.ask()
        self.app.things.close(self.thing["id"], "the user said it is done")
        self.assertEqual(self.held(ident)["status"], WITH_ITS_THING)
        [card] = self.cards(ident)
        meta = card["metadata"]
        self.assertEqual(meta.get("ended", {}).get("thing"), self.thing["id"])
        self.assertEqual(meta.get("quick"), [])
        self.assertTrue(card["read"])
        self.assertEqual(self.carried, [], "no run told - it is over")

    def test_a_question_asked_before_it_kept_its_thing_ends_too(self) -> None:
        ident = self.ask()
        row = self.held(ident)
        payload = dict(row["payload"])
        payload.pop("thing", None)
        self.app.db.execute("UPDATE approvals_held SET payload = ? WHERE id = ?", (json.dumps(payload), ident))
        self.app.things.close(self.thing["id"], "done", status="done")
        self.assertEqual(self.held(ident)["status"], WITH_ITS_THING)

    def test_a_follow_up_card_of_the_thing_still_asking_ends(self) -> None:
        told = self.app.notifications.notify("Follow-up: the volunteer form", "Waiting for your answer.", force=True,
                                             metadata={"notify_model": {"project": self.thing["id"]},
                                                       "quick": [{"label": "Done"}]})
        ident = str(told.id)
        self.app.things.close(self.thing["id"], "done")
        self.assertIn("ended", self.app.notifications.get(ident)["metadata"])

    def test_its_run_paused_for_the_user_is_let_go(self) -> None:
        let_go = []
        self.app._runs_of_thing = lambda thing: ["run_form"]
        self.app.work.let_go = lambda run, why: let_go.append((run, why)) or True
        self.ask()
        out = self.app._end_cards_of_thing(self.thing["id"], "done")
        self.assertEqual(out["runs"], ["run_form"])
        self.assertEqual(let_go, [("run_form", "its thing was done")])

    def test_another_things_question_stays(self) -> None:
        other = self.app.things.add("Book the ferry for the island trip", status="open")
        self.runs["run_ferry"] = {"id": "run_ferry", "plan": {"work_stage": {"project": other["id"]}}}
        ident = self.ask("run_ferry")
        self.app.things.close(self.thing["id"], "done")
        self.assertEqual(self.held(ident)["status"], "open")
        self.assertNotIn("ended", self.cards(ident)[0]["metadata"])


class APressedCardEndsWithItsThingTests(_Case):
    """The user, 2026-12-08: "为什么这个明明done了，还是waiting for others" - "I did it" pressed on a card, its thing done
    after: the card stood as it was before the press, under Waiting on others."""

    def card(self):
        return self.app.work_activity.add({"work": self.thing["title"], "project": self.thing["id"], "needs": "others",
                                           "acted": {"do": "did_mine", "text": "", "at": "2026-12-08T18:19:03+00:00"},
                                           "replied": {"do": "did_mine", "words": "I did it"}})

    def test_its_thing_done_the_pressed_card_done(self) -> None:
        card = self.card()
        self.app.things.close(self.thing["id"], "the user did their part", status="done")
        self.app.chat_work.refresh(thing=self.thing["id"])
        self.assertEqual(self.app.work_activity.get(card["id"])["needs"], "done")

    def test_its_thing_closed_the_pressed_card_closed(self) -> None:
        card = self.card()
        self.app.things.close(self.thing["id"], "not needed")
        self.app.chat_work.refresh(thing=self.thing["id"])
        self.assertEqual(self.app.work_activity.get(card["id"])["needs"], "closed")

    def test_its_thing_going_on_the_press_stands(self) -> None:
        card = self.card()
        self.app.things.update(self.thing["id"], status="waiting", waiting={"for": "the warden's list"})
        self.app.chat_work.refresh(thing=self.thing["id"])
        self.assertEqual(self.app.work_activity.get(card["id"])["needs"], "others", "as it stood, its reply shown")


class OnlyMarkedTests(_Case):
    """The user, 2026-12-08: "所有都是只标记" - a press opened its thing by code, the minute's look carried its session on
    while the work step closed it."""

    def test_a_reply_on_a_work_card_keeps_a_waiting_thing_waiting_and_marked(self) -> None:
        self.app.things.update(self.thing["id"], status="waiting", waiting={"for": "the user's answer"})
        rounds = []
        self.app.work_stage.after_pictures_round = lambda report=None: rounds.append(report) or True
        self.app.chat_work._hand(self.app.things.get(self.thing["id"]), "I did it - my part is done")
        kept = self.app.things.get(self.thing["id"])
        self.assertEqual(kept["status"], "waiting", "never opened by code")
        self.assertIn("I did it", kept["woken_why"])
        self.assertIn(self.thing["id"], [one["id"] for one in self.app.things.woken()], "for the work step to judge")
        self.assertEqual(rounds, [{"woken": self.thing["id"]}])


class ClosedWithADoubtTests(_Case):
    """The user, 2026-12-08: "是A" - a thing closed while something stays unconfirmed: one card of it, the rest ended."""

    def closing(self, **more):
        from test_things import _Model
        self.app.things.wake(self.thing["id"], "the user replied on its Work card: I did it", open_it=False)
        self.app.work_step.models = _Model([json.dumps({"things": [dict({
            "thing": self.thing["id"], "status": "done", "class": "mine", "why": "the user said the form is done"},
            **more)]})])
        doubts = []
        self.app.work_stage.doubt_left = lambda thing, doubt: doubts.append((thing, doubt)) or {}
        self.app.work_step.classify()
        return doubts

    def test_a_doubt_said_on_closing_is_one_card(self) -> None:
        doubts = self.closing(doubt="It may have gone in as Yes - the form's own page can say.")
        self.assertEqual(self.app.things.get(self.thing["id"])["status"], "done")
        self.assertEqual(doubts, [(self.thing["id"], "It may have gone in as Yes - the form's own page can say.")])

    def test_no_doubt_no_card(self) -> None:
        self.assertEqual(self.closing(), [])

    def test_the_work_step_is_told_when_to_say_one(self) -> None:
        from personalized_agent.agent.things import work_step
        self.assertIn("CLOSING A THING WITH A DOUBT LEFT", work_step.SYSTEM)

    def test_the_doubt_goes_to_the_hand_off_as_a_report(self) -> None:
        stage = self.app.work_stage
        told = []
        stage.deliver = told.append
        stage._chat_owned = lambda project: False
        entry = stage.doubt_left(self.thing["id"], "It may have gone in as Yes.")
        self.assertEqual(entry["status"], "closed - not confirmed")
        self.assertIn("It may have gone in as Yes.", entry["summary"])
        self.assertEqual(len(told), 1)


class AskedOnceTests(_Case):
    def report(self):
        return {"source": "session", "status": WAITING_ANSWER, "run": "run_form", "project": self.thing["id"],
                "summary": "Waiting for the user's answer about the form."}

    def test_a_report_waiting_for_its_own_open_question_is_not_told(self) -> None:
        self.ask()
        stage = self.app.work_stage
        told = []
        stage.deliver = told.append
        stage._chat_owned = lambda project: False
        entry = stage._report(self.report())
        self.assertEqual(told, [])
        [mine] = [one for one in stage.handoff.entries() if one["id"] == entry["id"]]
        self.assertEqual(mine["state"], "dropped")

    def test_its_question_answered_the_report_is_told(self) -> None:
        ident = self.ask()
        self.assertTrue(self.app.approvals.decide(f"held:{ident}", True, "Yes, sent")["done"])
        stage = self.app.work_stage
        told = []
        stage.deliver = told.append
        stage._chat_owned = lambda project: False
        stage._report(self.report())
        self.assertEqual(len(told), 1)


if __name__ == "__main__":
    unittest.main()
