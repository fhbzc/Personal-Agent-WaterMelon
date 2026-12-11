"""WHAT THE USER SENT, AND WHAT IS PREPARED BEFORE IT IS WANTED (the user, 2026-11-25). An agent's draft the user sent
is the agent's approved example, not the user's own; the user's own words to a person, said by the state step, are
kept with the contact. A waiting to-do its record says may be prepared is worked now - and what is made is handed
over only when what it waits for comes. Everything here is made up."""
from __future__ import annotations

import json
from types import SimpleNamespace

from support import TemporaryAgent
from test_work_stage import _Stage, _todo

import unittest

from personalized_agent.learning import example_sources as S


class TheSentDraftTests(unittest.TestCase):

    def test_a_message_that_is_a_draft_is_found_so(self) -> None:
        draft = ("Dear Prof. Hale,\n\nI am writing in strong support of Lin Yue's application. Over the past year she "
                 "built the evaluation pipeline for our agent study and ran every experiment herself.\n\nBest,\nR.")
        sent = draft.replace("\n\n", "\n").replace("Best,", "Best regards,")
        self.assertTrue(S.from_a_draft(sent, [draft]))
        self.assertFalse(S.from_a_draft("Thanks, see you on Friday at the lab meeting - I will bring the slides "
                                        "and the printed schedule for everyone.", [draft]))
        self.assertFalse(S.from_a_draft(sent, []))


class TheUsersOwnWordsTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def test_what_the_state_step_says_the_user_wrote_is_kept_with_the_contact(self) -> None:
        lin = self.app.connections.add("Lin Yue", by="user")
        words = "Email the professor first and copy me - I'll draft the letter this week."
        self.app.heartbeat._write_states("task_1", [{
            "title": "They are helping Lin Yue get a recommendation letter.", "detail": "A chat.", "minutes": 3,
            "starts_at": "2026-11-23T16:30:00+00:00", "ends_at": "2026-11-23T16:33:00+00:00",
            "people": [{"id": lin["id"], "name": "Lin Yue", "did": "asked for a letter", "user_wrote": [words]},
                       {"name": "Someone Unlisted", "user_wrote": ["not kept: no contact"]}]}])
        kept = self.app.connections.writing(lin["id"])
        self.assertEqual([one["text"] for one in kept], [words])
        # And a sent draft found so, among the library's candidates.
        candidates = S.message_candidates(self.app.db, lambda key, at: True, drafts=[words + " Thanks!"])
        mine = [one for one in candidates if one.key.startswith("writing:")]
        self.assertEqual([one.tier for one in mine], ["approved"])


class ThePreparedTests(_Stage):

    def test_prepared_now_and_handed_over_only_when_it_comes(self) -> None:
        waiting = dict(_todo("td-lin", "Draft Lin Yue's letter for Prof. Hale"), state="waiting", prepare=True,
                       waiting={"for": "Lin Yue's email to Prof. Hale", "from": "Lin Yue",
                                "seen_by": "a new email from her in the thread", "until": ""})
        self.project("proj_lin", "Lin Yue's letter", [waiting])

        def first(request):
            prompt = request.messages[0]["content"]
            self.assertIn("WAITING for Lin Yue's email to Prof. Hale", prompt)
            self.assertIn("may be PREPARED now", prompt)
            return json.dumps({"items": [{"project": "proj_lin", "todo": "td-lin", "class": "session", "urgent": False,
                                          "why": "a draft to have ready", "instruction": "Draft the letter"}]})

        self.answer(first)
        self.round()
        self.assertEqual([one["project"] for one in self.engine.begun], ["proj_lin"])
        self.engine.end("run_1", report="Drafted the letter.")
        self.stage.look()
        self.assertEqual(self.told, [], "held: what it waits for has not come")
        self.assertIn("held", self.stage._state())
        # The record sees her email: the to-do is open now.
        self.project("proj_lin", "Lin Yue's letter", [dict(waiting, state="open", prepare=None)])
        self.answer(json.dumps({"items": [{"project": "proj_lin", "todo": "td-lin", "class": "skip",
                                           "urgent": False, "why": "done already"}]}))
        self.round()
        self.assertEqual(len(self.told), 1)
        self.assertEqual(self.told[0]["prepared"]["why"], "what it waited for came")
        self.assertEqual(self.stage._state().get("held"), {})


if __name__ == "__main__":
    unittest.main()
