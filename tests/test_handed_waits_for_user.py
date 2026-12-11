"""A DRAFT THE USER SENDS, HANDED OVER: THE THING WAITS FOR THEM; NEVER PICKED UP AGAIN WITHOUT NEWS; EVERY PICK-UP TOLD
WHAT WAS HANDED (the user, 2026-11-30: "不能只有一个进行中，这个应该要改成waiting之类的"; "每次Pick up的时候都要说明之前的完成的卡的
内容，告诉他之前做过了就append或者不做" - "改"). Everything here is made up."""

from __future__ import annotations

import unittest

import support  # noqa: F401
from support import TemporaryAgent

from test_work_stage import _Stage


class NotPickedUpAgainWithoutNewsTests(_Stage):

    def order(self, *todos, woken=False):
        return {"items": [dict({"todo": ident, "text": f"the to-do {ident}"}, **({"woken_by": "a word"} if woken
                                                                                   else {}))
                          for ident in todos], "urgent": False, "rank": 1, "read_also": []}

    def test_never_begun_for_a_thing_done_or_waiting_for_the_user(self) -> None:
        stage = self.stage
        self.assertFalse(stage._thing_rests("th_1"), "nothing said of it: as before")
        stage.thing_status = lambda thing: {"th_done": "done", "th_wait": "waiting", "th_open": "open"}[thing]
        self.assertTrue(stage._thing_rests("th_done"))
        self.assertTrue(stage._thing_rests("th_wait"))
        self.assertFalse(stage._thing_rests("th_open"))
        # LOOKED AT THE MOMENT A RUN WOULD BEGIN FOR IT (22:21:17 done, 22:21:19 begun again from an order taken before)
        from pathlib import Path
        source = (Path(__file__).resolve().parents[1] / "personalized_agent" / "agent" / "work_stage" / "stage.py"
                  ).read_text(encoding="utf-8")
        self.assertIn("and not self._thing_rests(str(one.get(\"todo\") or \"\")))]", source)


class ItWaitsForTheUserTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def test_a_wait_said_short_in_parts_the_users_one_card(self) -> None:
        """The user, 2026-12-01: "waiting on others, 是不是应该就写waiting on 什么，而不是整个的描述"; several at once - "同一个
        事情，两个task?" - one card, under Waiting for you while any part is theirs."""
        from personalized_agent.agent.work_stage import waits
        self.assertIn("label", waits.SPEC.input_schema["required"])
        self.assertIn("also", waits.SPEC.input_schema["properties"])
        refused = waits.checked({"todo": "th_1", "waits_for": "the review", "how": "other", "on": "someone else"}, [])
        self.assertIn("label", refused[1])
        wait, why = waits.checked({
            "todo": "th_1", "label": "Store review of 0.0.12", "on": "someone else", "how": "other",
            "waits_for": "the store's review of version 0.0.12 on the listed item", "from": "the store",
            "also": [{"label": "Re-accept the agreement", "on": "you",
                      "waits_for": "the user re-accepts the store's developer agreement"}]}, [])
        self.assertEqual(why, "")
        self.assertEqual(wait["on"], "you", "a part on the user: theirs to do - Waiting for you")
        self.assertEqual([one["label"] for one in waits.parts_of(wait)],
                         ["Re-accept the agreement", "Store review of 0.0.12"], "the user's first")
        self.assertIn("Store review of 0.0.12: the store's review", wait["for"], "every part, for its arrival")
        self.assertIn("each part in `also` needs its label",
                      waits.checked({"todo": "th_1", "label": "x", "on": "you", "how": "other", "waits_for": "x",
                                     "also": [{"on": "you"}]}, [])[1])
        # one set before it had parts: itself one part, its label the start of what it waits for
        old = waits.parts_of({"for": "the keeper's tide readings for the week", "from": "the keeper", "how": "person"})
        self.assertEqual((len(old), old[0]["on"], old[0]["label"]), (1, "someone else", "the keeper's tide readings for the week"))
        self.assertEqual(len(waits.parts_of({"for": "x" * 200})[0]["label"]), waits.LABEL_MOST, "a long one cut short")

    def test_whom_it_waits_on_is_the_works_to_say_never_code(self) -> None:
        """The user, 2026-11-30: "这个难道不能都由agent决定吗 ... 把stage变成waiting的时候，agent可以说是waiting for 谁" -
        "按这个改": set_waiting says on whom; a draft handed over no longer makes its thing wait by code."""
        from personalized_agent.agent.work_stage import waits
        self.assertIn("on", waits.SPEC.input_schema["required"])
        self.assertEqual(waits.SPEC.input_schema["properties"]["on"]["enum"], list(waits.ON))
        self.assertIn("a draft you handed over for them to send themselves", waits.SPEC.description)
        wait, why = waits.checked({"label": "a wait", "todo": "th_1", "waits_for": "they send the reply", "how": "other", "on": "you"}, [])
        self.assertEqual((why, wait["on"]), ("", "you"))
        # one set before it was asked: from the user - on them; a day - a time or a thing; else someone else
        self.assertEqual(waits.on_of("", "other", "you"), "you")
        self.assertEqual(waits.on_of("", "date"), "a time or a thing")
        self.assertEqual(waits.on_of("", "person", "Ada"), "someone else")
        things = self.app.things
        draft = things.add("Reply to the harbour master", "reply")
        self.app.work_step.after_report({"todos": [draft["id"]], "status": "done", "run": "run_h", "summary": "ready",
                                         "deliverable": [{"title": "Reply to the harbour master", "kind": "message"}]})
        self.assertEqual(things.get(draft["id"])["status"], "done", "no wait forced by code - the work sets it")
        from pathlib import Path
        js = (Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web" / "notes.js").read_text("utf-8")
        self.assertIn('if (one.waiting) return one.waiting_on && one.waiting_on.on === "you" ? "waiting" : "others";', js)
        from personalized_agent.agent.work import chat_work
        import inspect
        source = inspect.getsource(chat_work.ChatWork.activities)
        self.assertIn("if wait and one.get(\"needs\") not in FOR_THE_USER:", source, "never over an answer, a review, a Resume")


class EveryPickUpToldWhatWasHandedTests(unittest.TestCase):

    def test_the_same_text_renamed_is_that_card(self) -> None:
        from personalized_agent.agent.work import handed
        first = {"kind": "message", "title": "Reply to the harbour master", "text": "Dear harbour master, ..."}
        again = {"kind": "message", "title": "WeChat reply - harbour", "text": "Dear  harbour master, ..."}
        other = {"kind": "message", "title": "Reply to the ferry office", "text": "Dear ferry office, ..."}
        items = handed.kept(handed.kept([first], other), again)
        self.assertEqual([one["title"] for one in items], ["Reply to the ferry office", "WeChat reply - harbour"])

    def test_its_brief_lists_them_and_how_to_change_one(self) -> None:
        from personalized_agent.agent.work.runner import handed_so_far
        said = handed_so_far([{"kind": "message", "title": "Reply to the harbour master", "to": ["the harbour master"],
                               "app": "WeChat", "text": "Dear harbour master, the tide table is attached.",
                               "at": "2026-11-30T22:26:07+00:00"}])
        self.assertIn('[message] "Reply to the harbour master" to the harbour master in WeChat, handed 2026-11-30T22:26',
                      said)
        self.assertIn("Dear harbour master, the tide table is attached.", said)
        self.assertIn("hand it with EXACTLY ITS TITLE above: it replaces that card", said)
        self.assertIn("do not hand it again", said)
        self.assertEqual(handed_so_far([]), "")


if __name__ == "__main__":
    unittest.main()
