"""HOW THE SAME KIND OF THING WAS HANDLED BEFORE (the user, 2026-11-25: "type list, exact match"): earlier items of
the same kind and type - another person's letter request is one - found by an exact match of the label, a merged
label counted as the one it was merged into; near labels tidied by the small model. Everything here is made up."""
from __future__ import annotations

import json
import unittest

from support import TemporaryAgent

from personalized_agent.agent.states import lookups as L


class _Base(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.items = self.app.items
        self.hale = self.app.connections.add("Prof. Hale", by="user")

    def item(self, state, seen, kind, label, text, quote, project="p1", status="open", became=""):
        ident = self.items.add_for_state(state, seen, [{
            "kind": kind, "type": label, "text": text, "quote": quote,
            "who": [{"id": self.hale["id"], "name": "Prof. Hale"}], "due": "", "condition": ""}])[0]
        self.app.db.execute("UPDATE state_items SET project_id = ?, status = ?, became = ? WHERE id = ?",
                            (project, status, became, ident))
        self.app.db.execute("INSERT OR IGNORE INTO person_matters (person_id, project_id, scope, task_id, state_id, at)"
                            " VALUES (?, ?, 'live', '', ?, ?)", (self.hale["id"], project, state, seen))
        return ident


class ThePrecedentsTests(_Base):

    def test_the_same_kind_and_type_is_found_another_is_not(self) -> None:
        nora = self.item("state_z", "2026-11-11T10:00:00+00:00", "user_promised", "recommendation letter request",
                         "The user will send Prof. Hale a description of Nora's work.", "I'll send him a description",
                         project="p-nora", status="handled", became="todo:td-z")
        self.item("state_r", "2026-11-12T10:00:00+00:00", "user_promised", "review a paper draft",
                  "The user will review the draft.", "I'll look at it", project="p-paper")
        now = self.item("state_n", "2026-11-25T10:00:00+00:00", "user_promised", "recommendation letter request",
                        "The user will draft Lin Yue's letter.", "I'll draft it", project="p-lin")
        found = self.items.precedents("user_promised", "recommendation letter request", besides=[now])
        self.assertEqual([one["id"] for one in found], [nora])
        self.assertEqual(found[0]["became"], "todo:td-z")
        # What came next with the same person: the paper review, then the new letter.
        self.assertEqual([one["state"] for one in found[0]["after"]], ["state_r", "state_n"])
        self.assertEqual(self.items.precedents("asked_of_user", "recommendation letter request"), [])

    def test_a_merged_label_counts_as_the_one_it_went_into(self) -> None:
        old = self.item("state_o", "2026-11-01T10:00:00+00:00", "asked_of_user", "reference letter request",
                        "Ana asked for a reference.", "could you write me a reference?", status="handled",
                        became="todo:td-a")
        self.items.use_type("recommendation letter request")
        self.assertTrue(self.items.merge_types("recommendation letter request", "reference letter request", "one kind"))
        self.assertEqual([one["id"] for one in self.items.precedents("asked_of_user",
                                                                     "recommendation letter request")], [old])

    def test_the_tool_and_the_lines_given_up_front(self) -> None:
        self.item("state_z", "2026-11-11T10:00:00+00:00", "user_promised", "recommendation letter request",
                  "The user will send a description of Nora's work.", "I'll send him a description",
                  status="handled", became="todo:td-z")
        now = self.item("state_n", "2026-11-25T10:00:00+00:00", "user_promised", "recommendation letter request",
                        "The user will draft Lin Yue's letter.", "I'll draft it", project="p-lin")
        lookups = self.app.work_stage.lookups_for("p-lin")
        said = lookups.run("find_precedents", {"id": now})
        self.assertIn("I'll send him a description", json.dumps(said, ensure_ascii=False))
        self.assertIn("became todo:td-z", said["earlier"][0])
        text = L.items_text(self.items.of_project("p-lin"),
                            earlier=lambda one: L.precedent_lines(self.items, self.app.states, one))
        self.assertIn("earlier of this type", text)
        self.assertIn("I'll send him a description", text)


class TheTidyTests(_Base):

    def test_near_labels_are_looked_at_once_and_merged_when_the_model_says_so(self) -> None:
        self.items.use_type("recommendation letter request")
        self.app.db.execute("UPDATE item_types SET to_tidy = '[]'")              # looked at before
        self.items.use_type("recommendation letter requests", "none fit")
        self.items.use_type("meeting scheduling", "none fit")
        asked = []

        def decide(pairs):
            asked.append(pairs)
            return [{"a": a, "b": b, "same": True, "keep": b, "why": "plural"} for a, b, _s in pairs]

        said = self.items.tidy_types(decide)                              # no model of meanings: shared words
        self.assertEqual(said, {"pairs": 1, "merged": 1})
        self.assertEqual([(a, b) for a, b, _s in asked[0]],
                         [("recommendation letter requests", "recommendation letter request")])
        self.assertEqual(self.items.canonical("recommendation letter requests"), "recommendation letter request")
        self.assertEqual(self.items.tidy_types(decide), {"pairs": 0, "merged": 0})   # looked at once

    def test_the_heartbeat_tidies_on_the_small_model(self) -> None:
        self.items.use_type("recommendation letter request")
        self.app.db.execute("UPDATE item_types SET to_tidy = '[]'")
        self.items.use_type("recommendation letter requests", "none fit")
        seen = []

        class _Model:
            def invoke(self, request, role=None):
                seen.append((request.task, role))
                from types import SimpleNamespace
                return SimpleNamespace(text=json.dumps({"pairs": [{"a": "recommendation letter requests",
                                                                   "b": "recommendation letter request",
                                                                   "same": True, "keep": "b"}]}),
                                       tool_calls=[], usage=None, stop_reason="end_turn", raw_content=None)

        self.app.heartbeat.models = _Model()
        self.app.heartbeat._embedder = None
        said = self.app.heartbeat._tidy_item_types()
        self.assertEqual(seen, [("heartbeat:item_types_tidy", "fast_reply")])
        self.assertEqual(said["pairs"], 1)
        # "keep": "b" is not a label as given: nothing merged.
        self.assertEqual(said["merged"], 0)


if __name__ == "__main__":
    unittest.main()
