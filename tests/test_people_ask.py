"""WHAT PEOPLE KNOW, HOW THEY STOOD, WHAT PASSED WITH THEM - AND FINDING WHOM TO ASK (the user, 2026-12-01: "全加上";
"怎么问也是模型自己判断的，问的数字什么都没有上限"; "相当于有个connections.md ... work要问人的话再给他connections.md" - "每次都
告诉模型存在这么一个.md, 他可以读"). Fictional people only; no model called."""
from __future__ import annotations

import inspect
import unittest

import support  # noqa: F401
from support import ROOT, TemporaryAgent

from personalized_agent.heartbeat.connections import people as people_step


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.store = self.app.connections
        self.ada = self.store.add("Ada Kestrel", by="user", relationships=["colleague"],
                                  affiliations=[{"org": "Harbour Institute", "role": "engineer"}])
        self.bram = self.store.add("Bram Tolliver", by="user", relationships=["friend"])


class WhatTheyKnowTests(_Base):

    def test_kept_with_what_shows_it_and_when_seen_again(self) -> None:
        self.store.know(self.ada["id"], [{"what": "DNS setup", "evidence": ["ev_1"]}], source="screen",
                        at="2026-11-20T10:00:00+00:00")
        kept = self.store.know(self.ada["id"], [{"what": "dns  setup", "evidence": ["ev_2"]},
                                                {"what": "Tide tables", "evidence": ["ev_3"]}],
                               source="screen", at="2026-12-01T10:00:00+00:00")
        dns = kept[0]
        self.assertEqual((dns["what"], dns["first"][:10], dns["last"][:10]), ("DNS setup", "2026-11-20", "2026-12-01"))
        self.assertEqual(dns["evidence"], ["ev_1", "ev_2"])
        self.assertEqual([one["what"] for one in self.store.get(self.ada["id"])["knows"]], ["DNS setup", "Tide tables"])

    def test_the_people_step_says_it_and_is_shown_it(self) -> None:
        said = people_step.apply(self.store, [{"action": "update", "person_id": self.bram["id"], "name": "Bram Tolliver",
                                               "knows": [{"what": "reinforcement learning", "evidence": ["ev_9"]}]}])
        self.assertEqual(said[0].get("knows"), 1)
        self.assertEqual(self.store.get(self.bram["id"])["knows"][0]["evidence"], ["ev_9"])
        self.assertIn('"knows": [{"what": "a field or skill', people_step.RETURNS)
        # The instructions made shorter (524f917): its words as they are now, read as one line.
        # INFERRED FROM WHO THEY ARE, marked so (the user, 2026-12-04).
        self.assertIn('with "inferred": true and "basis" saying from what', " ".join(people_step.INSTRUCTION.split()))


class OverTimeAndWhatPassedTests(_Base):

    def test_how_they_stood_from_when_to_when(self) -> None:
        self.store.edit(self.bram["id"], by="agent", reason="seen", relationships=["colleague"])
        spans = self.store.timeline(self.bram["id"], "relationships")
        self.assertEqual([one["value"] for one in spans], [["friend"], ["colleague", "friend"]], "the agent adds, the new one first")
        self.assertEqual(spans[-1]["to"], "", "the one now, open-ended")
        self.assertEqual(spans[0]["to"], spans[1]["from"])

    def test_what_passed_added_never_changed_and_on_their_card(self) -> None:
        self.assertIsNotNone(self.store.note_passed(self.ada["id"], "Asked about the harbour DNS; answered next day, "
                                                    "right", by="a work: th_harbour", evidence=["sm_1"]))
        self.assertIsNone(self.store.note_passed("person_nobody", "x", by="the chat"))
        passed = self.store.passed(self.ada["id"])
        self.assertEqual((passed[0]["by"], passed[0]["evidence"]), ("a work: th_harbour", ["sm_1"]))
        card = self.app.people_cards.card_text(self.app.people_cards.card(self.ada["id"]))
        self.assertIn("what passed with them, newest first:", card)
        self.assertIn("Asked about the harbour DNS", card)

    def test_the_last_word_on_the_society_from_the_letters_alone(self) -> None:
        self.store.add_account(self.ada["id"], "Agents Society", "pa-ADA-0001", "", source="the user said so")
        self.app.db.execute("INSERT INTO society_messages (id, direction, status, peer_id, peer_name, subject, text, "
                            "created_at, updated_at, sent_at) VALUES ('sm_o', 'out', 'sent', 'pa-ADA-0001', 'Ada', "
                            "'The harbour DNS', 'Which record?', '2026-11-30T10:00:00+00:00', '2026-11-30T10:00:00+00:00', "
                            "'2026-11-30T10:00:00+00:00')")
        card = self.app.people_cards.card(self.ada["id"])
        self.assertEqual(card["society"], "last written to 2026-11-30 (“The harbour DNS”), no answer yet")
        self.app.db.execute("INSERT INTO society_messages (id, direction, status, peer_id, peer_name, subject, text, "
                            "created_at, updated_at) VALUES ('sm_i', 'in', 'received', 'pa-ADA-0001', 'Ada', 'Re', 'A', "
                            "'2026-12-01T09:00:00+00:00', '2026-12-01T09:00:00+00:00')")
        self.assertIn("answered 2026-12-01", self.app.people_cards.card(self.ada["id"])["society"])


class FindingWhomToAskTests(_Base):

    def setUp(self) -> None:
        super().setUp()
        self.store.know(self.ada["id"], [{"what": "DNS setup", "evidence": ["ev_1"]}])
        self.store.add_account(self.ada["id"], "Agents Society", "pa-ADA-0001", "", source="the user said so")
        self.ask = self.app.people_ask_for("a work: th_harbour")

    def test_by_what_they_know_how_they_stand_and_the_society(self) -> None:
        found = self.ask.run("find_people", {"knows": "dns"})
        self.assertEqual(found["found"], 1)
        self.assertIn("Ada Kestrel", found["people"])
        self.assertIn("knows: DNS setup", found["people"])
        self.assertEqual(self.ask.run("find_people", {"relationship": "friend"})["found"], 1)
        self.assertEqual(self.ask.run("find_people", {"on_society": True})["found"], 1)
        self.assertEqual(self.ask.run("find_people", {"org": "harbour institute"})["found"], 1)
        self.assertEqual(self.ask.run("find_people", {"knows": "dns", "relationship": "friend"})["found"], 0)

    def _asking(self):
        notes = __import__("personalized_agent.common.step_notes", fromlist=["StepNotes"])
        return notes.StepNotes("asking", notes.steps_root(self.app.paths.data_dir))

    def test_asking_md_with_the_first_search_and_read_on_asking(self) -> None:
        self._asking().write_md("Never ask my advisor about code.", why="the user said so")
        first = self.ask.run("find_people", {"words": "Ada"})
        self.assertIn("HOW TO ASK PEOPLE HERE (asking.md", first["rules"])
        self.assertNotIn("THE USER'S RULES", first["rules"], "said neutrally: the md is the agent's to keep")
        self.assertIn("Never ask my advisor about code.", first["rules"])
        self.assertNotIn("rules", self.ask.run("find_people", {"words": "Ada"}), "given once in a run")
        self.assertIn("rules", self.ask.run("read_asking_rules", {}))

    def test_what_asking_taught_written_into_asking_md(self) -> None:
        said = self.ask.run("note_asking_rule", {"new": "- Ask on the Society first; mail is answered late.",
                                                 "why": "Ada answered there within the hour"})
        self.assertTrue(said["written"])
        self.assertIn("Ask on the Society first", self._asking().md())
        self.assertFalse(self.ask.run("note_asking_rule", {"new": "- Ask on the Society first; mail is answered "
                                                           "late.", "why": "again"})["written"], "once only")
        self.assertIn("error", self.ask.run("note_asking_rule", {"new": "- x", "why": ""}))
        self.assertIn("a work: th_harbour", self._asking().md_history()[-1]["why"])

    def test_a_category_finds_every_wording_in_it_and_is_listed_with_the_first_search(self) -> None:
        self.store.know(self.ada["id"], [{"what": "name servers"}])
        self.store.file_under("knows", "DNS setup", "web hosting")
        self.store.file_under("knows", "name servers", "web hosting")
        first = self.ask.run("find_people", {"knows": "web hosting"})
        self.assertEqual(first["found"], 1)
        self.assertIn("knows: web hosting (2)", first["categories"])
        self.assertNotIn("categories", self.ask.run("find_people", {"knows": "web hosting"}))
        self.assertEqual(self.ask.run("find_people", {"knows": "gardening"})["found"], 0)

    def test_inferred_knows_shown_apart_on_the_card(self) -> None:
        self.store.know(self.ada["id"], [{"what": "ocean modelling", "inferred": True,
                                          "basis": "an oceanographer at the Harbour Institute"}])
        card = self.ask.run("find_people", {"words": "Ada"})["people"]
        self.assertIn("knows: DNS setup", card)
        self.assertIn("may know (inferred, not seen shown): ocean modelling (from an oceanographer", card)
        # Seen shown later: no longer a guess.
        kept = self.store.know(self.ada["id"], [{"what": "ocean modelling", "evidence": ["ev_9"]}])
        self.assertFalse(next(one for one in kept if one["what"] == "ocean modelling").get("inferred"))

    def test_what_passed_noted_by_the_work(self) -> None:
        said = self.ask.run("note_with_person", {"person": self.ada["id"], "what": "Answered the DNS question"})
        self.assertEqual(said["noted"]["by"], "a work: th_harbour")
        self.assertIn("error", self.ask.run("note_with_person", {"person": "", "what": "x"}))

    def test_offered_to_the_chat_and_to_every_work_told_of_its_md(self) -> None:
        listed = getattr(self.app.agent.tools, "specs", [])
        names = {spec.name for spec in (listed() if callable(listed) else listed)}
        source = (ROOT / "personalized_agent" / "app.py").read_text(encoding="utf-8")
        self.assertIn("_people_ask.add_tools(self.agent.tools, self.agent_people)", source)
        if names:
            self.assertTrue({"find_people", "read_asking_rules", "note_asking_rule", "note_with_person"} <= names)
        from personalized_agent.agent.work import runner
        self.assertIn('people_for(f"a work: {project or self.id}")', inspect.getsource(runner))
        from personalized_agent.agent.work_stage.stage import HOW_YOU_WORK
        self.assertIn("asking.md (read_asking_rules", HOW_YOU_WORK)
        self.assertNotIn("most", HOW_YOU_WORK[HOW_YOU_WORK.index("PEOPLE WHO CAN HELP"):HOW_YOU_WORK.index("THE USER'S CALENDAR")]
                         .replace("how many", ""), "no number set on asking")
        from personalized_agent.agent.chat_writes import STEPS_WRITTEN
        self.assertIn("asking", STEPS_WRITTEN)
        self.assertIn("connections", STEPS_WRITTEN)
        from personalized_agent.common.step_notes import step_of
        self.assertEqual(step_of("asking").md, "asking.md")
        self.assertEqual(step_of("connections").md, "connections.md")


if __name__ == "__main__":
    unittest.main()
