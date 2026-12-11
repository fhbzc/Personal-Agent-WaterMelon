"""THE WORK SCHEDULER AS A SESSION (the user, 2026-11-25): given each to-do's own words and the people's cards, it may
look - the items, the states, the people, the projects - and two to-dos named together are done in one session.
Everything here is made up."""
from __future__ import annotations

import json
from types import SimpleNamespace

from test_work_stage import _Stage, _todo


def _usage():
    return SimpleNamespace(input_tokens=200, output_tokens=20)


class _Looking:
    """A model that says what it is told to, call by call: a list is tool calls, a text an answer."""

    def __init__(self, turns):
        self.turns, self.asked = list(turns), []

    def invoke(self, request, role=None):
        self.asked.append(request)
        said = self.turns.pop(0) if self.turns else ""
        if callable(said):
            said = said(request)
        if isinstance(said, list):
            return SimpleNamespace(tool_calls=[SimpleNamespace(id=f"c{n}", name=name, arguments=args)
                                               for n, (name, args) in enumerate(said)],
                                   text="", raw_content=[], usage=_usage(), stop_reason="tool_use")
        return SimpleNamespace(tool_calls=[], text=said, raw_content=None, usage=_usage(), stop_reason="end_turn")


class TheSchedulerLooksTests(_Stage):

    def setUp(self) -> None:
        super().setUp()
        self.stage.scheduler.item_store = self.app.items
        self.stage.scheduler.cards = self.app.people_cards
        self.stage.scheduler.calendar = self.app.states
        self.stage.scheduler.db = self.app.db
        self.hale = self.app.connections.add("Prof. Hale", by="user")
        self.app.db.execute("UPDATE connection_people SET summary = ? WHERE id = ?",
                            ("A sociology professor, the user's advisor.", self.hale["id"]))

    def _letter(self, project, student, text):
        ident = self.app.items.add_for_state(f"state_{project}", "2026-11-23T16:30:00+00:00", [{
            "kind": "user_promised", "type": "recommendation letter request", "text": text,
            "quote": f"email Prof. Hale and copy me - I'll draft {student}'s letter",
            "who": [{"id": self.hale["id"], "name": "Prof. Hale"}], "due": "", "condition": ""}])[0]
        self.app.db.execute("UPDATE state_items SET project_id = ?, status = 'handled' WHERE id = ?", (project, ident))
        self.app.db.execute("INSERT INTO person_matters (person_id, project_id, scope, task_id, state_id, at) "
                            "VALUES (?, ?, 'live', 't', ?, '2026-11-23T16:35:00+00:00')",
                            (self.hale["id"], project, f"state_{project}"))
        return ident

    def test_it_is_given_the_words_and_the_people_and_may_look(self) -> None:
        item = self._letter("proj_lin", "Lin Yue", "The user will draft Lin Yue's letter.")
        todo = dict(_todo("td-lin", "Draft Lin Yue's letter for Prof. Hale"), items=[item])
        self.project("proj_lin", "Lin Yue's letter", [todo])

        def first(request):
            prompt = request.messages[0]["content"]
            self.assertIn("said: [" + item + "] user_promised", prompt)
            self.assertIn("I'll draft Lin Yue's letter", prompt)
            self.assertIn("THE PEOPLE IN IT", prompt)
            self.assertIn("A sociology professor, the user's advisor.", prompt)
            names = [one.name for one in request.tools]
            for name in ("read_project", "person_history", "list_items", "read_state", "search_context"):
                self.assertIn(name, names)
            self.assertNotIn("mark_items", names)
            return [("person_history", {"id": self.hale["id"]})]

        def second(request):
            looked = json.dumps(request.messages[-1]["content"], ensure_ascii=False)
            self.assertIn("Lin Yue", looked)
            return json.dumps({"items": [{"project": "proj_lin", "todo": "td-lin", "class": "session",
                                          "urgent": False, "why": "a draft the user promised"}]})

        self.stage.models = self.stage.scheduler.models = self.model = _Looking([first, second])
        record = self.round()
        self.assertEqual(self.by_todo(record)["td-lin"]["class"], "session")
        self.assertEqual(record["looks"], 1)

    def test_two_named_together_each_go_on_in_their_own_run(self) -> None:
        """Done together in one session (2026-11-25) went with the sessions (the user, 2026-11-29: "我觉得你现在把项目
        经理那个逻辑整个删掉吧"): each thing its own run."""
        self.project("proj_lin", "Lin Yue's letter", [_todo("td-lin", "Draft Lin Yue's letter for Prof. Hale")])
        self.project("proj_ana", "Ana's letter", [_todo("td-ana", "Draft Ana's letter for Prof. Hale",
                                                        where="/projects/ana/notes.md")])
        answer = json.dumps({"items": [
            {"project": "proj_lin", "todo": "td-lin", "class": "session", "urgent": False, "why": "promised",
             "instruction": "Draft the letter", "together_with": ["td-ana"]},
            {"project": "proj_ana", "todo": "td-ana", "class": "small", "urgent": False, "why": "promised",
             "instruction": "Draft the letter", "together_with": ["td-lin"]}]})
        self.stage.models = self.stage.scheduler.models = self.model = _Looking([answer])
        record = self.round()
        got = self.by_todo(record)
        self.assertNotIn("together with", str(got["td-ana"].get("outcome") or ""))
        self.assertEqual([one["project"] for one in self.engine.begun], ["proj_lin", "proj_ana"], "each its own run")
        self.assertNotIn("Draft Ana's letter", self.engine.begun[0]["instruction"], "not merged into Lin's run")

    def _open_item(self, project, kind, text, quote, due=""):
        ident = self.app.items.add_for_state(f"state_{project}_{kind}", "2026-11-23T16:30:00+00:00", [{
            "kind": kind, "type": "recommendation letter request", "text": text, "quote": quote,
            "who": [{"id": self.hale["id"], "name": "Prof. Hale"}], "due": due, "condition": ""}])[0]
        self.app.db.execute("UPDATE state_items SET project_id = ? WHERE id = ?", (project, ident))
        return ident

    def test_unhandled_items_go_to_the_scheduler_every_round_and_are_not_done_twice(self) -> None:
        """THE USER, 2026-11-25: every round, whether or not the record was written again, its unhandled items go
        to the scheduler; what it did with one is not done again - nor when the record makes a to-do of it."""
        item = self._open_item("proj_lin", "deadline", "Lin Yue's applications close on 1 December.",
                               "12/1 ddl", due="2026-12-01")
        self.project("proj_lin", "Lin Yue's letter", [])

        def first(request):
            prompt = request.messages[0]["content"]
            self.assertIn(f"{item}: Lin Yue's applications close on 1 December.", prompt)
            self.assertIn("AN ITEM NOT YET IN ITS RECORD", prompt)
            self.assertIn("deadline estimate 2026-12-01", prompt)
            return json.dumps({"items": [{"project": "proj_lin", "todo": item, "class": "mine", "urgent": True,
                                          "why": "the user's own date"}]})

        self.stage.models = self.stage.scheduler.models = self.model = _Looking([first])
        record = self.round()
        self.assertEqual(self.by_todo(record)[item]["class"], "mine")
        handed = [one for one in self.stage.handoff.entries(("item",))]
        self.assertEqual(len(handed), 1, "to the notification model")
        # The record makes a to-do of it later: handed over once only, the item and the to-do being one.
        self.project("proj_lin", "Lin Yue's letter", [dict(_todo("td-ddl", "Lin Yue's deadline, 1 December",
                                                                 deadline={"kind": "firm", "date": "2026-12-01",
                                                                           "source": "x", "reason": ""}),
                                                           items=[item])])
        self.stage.models = self.stage.scheduler.models = self.model = _Looking([json.dumps({"items": [
            {"project": "proj_lin", "todo": "td-ddl", "class": "mine", "urgent": True, "why": "the user's own"}]})])
        self.round()
        self.assertEqual(len([one for one in self.stage.handoff.entries(("item",))]), 1)

    def test_a_session_begins_with_the_peoples_cards_and_may_look_them_up(self) -> None:
        self._letter("proj_lin", "Lin Yue", "The user will draft Lin Yue's letter.")
        self.stage.cards = self.app.people_cards
        self.project("proj_lin", "Lin Yue's letter", [_todo("td-lin", "Draft Lin Yue's letter for Prof. Hale")])
        answer = json.dumps({"items": [{"project": "proj_lin", "todo": "td-lin", "class": "session",
                                        "urgent": False, "why": "promised", "instruction": "Draft the letter"}]})
        self.stage.models = self.stage.scheduler.models = self.model = _Looking([answer])
        self.round()
        opening = self.engine.begun[0]["instruction"]
        self.assertIn("THE PEOPLE IN IT", opening)
        self.assertIn("A sociology professor, the user's advisor.", opening)
        # The run's lookups, as the application gives them.
        lookups = self.app.work_stage.lookups_for("proj_lin")
        names = [one.name for one in lookups.specs()]
        self.assertIn("person_history", names)
        self.assertNotIn("mark_items", names)
        self.assertIn("Prof. Hale", json.dumps(lookups.run("person_card", {"id": self.hale["id"]})))
