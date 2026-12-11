"""LEARNING (personalized_agent/learning/): the shared words, what is never
sent or kept, the agents' records, the places, whether a reason's condition
covers a job, reading a unit into cases and judgments, the reasons and how
they are revised, the update's clock, and what a reviewer is given. No model
is called: each model answer is made up here, and so is everything read -
fictional projects (a grant on coastal erosion, a restored motorcycle)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from personalized_agent.data_manage.storage.database import Database
from personalized_agent.learning import reasons as rs
from personalized_agent.learning import records
from personalized_agent.learning.find import Finder
from personalized_agent.learning.match import coverage, fits_its_cases
from personalized_agent.learning.places import Places
from personalized_agent.learning.reading import UnitReader
from personalized_agent.learning.reasons import Reasons
from personalized_agent.learning.scrub import scrub
from personalized_agent.learning.service import Learning
from personalized_agent.learning.store import LearningStore
from personalized_agent.learning.vocab import Vocabulary

#: These tests make their made-up projects in the system's folder for passing
#: files, which learning never reads: here it is a folder of its own instead.
_PASSING = Path(tempfile.gettempdir()) / "made-up-passing-files"
_temp_roots = mock.patch.object(records, "_temp_roots", lambda: [str(_PASSING)])


def reading_prompts():
    """The prompts a unit is read with: the user's own work, the earlier learning. (Someone
    else's went with the learning list, 2026-11-22.)"""
    from personalized_agent.learning.activity import EARLIER_PROMPT
    from personalized_agent.learning.reading import READ_PROMPT
    return READ_PROMPT, EARLIER_PROMPT


def setUpModule() -> None:
    _temp_roots.start()


def tearDownModule() -> None:
    _temp_roots.stop()


class _Config:
    """Settings in memory: what a test sets, else the default asked for."""

    def __init__(self, **values) -> None:
        self.values = dict(values)

    def get(self, key, default=None):
        return self.values.get(key, default)

    def set(self, key, value, internal=False):
        self.values[key] = value
        return value

    def all(self):
        return dict(self.values)


class _Base(unittest.TestCase):

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="learning-"))
        self.db = Database(self.dir / "agent.db")
        self.store = LearningStore(self.db)
        self.vocab = Vocabulary(self.db)
        self.vocab.ensure_fixed()

    def tearDown(self) -> None:
        self.db.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def case(self, title, **facets):
        return self.store.save_case({"unit_id": "u1", "title": title, "facets": facets})

    def judgment(self, case_id, obj="object:amount of text", direction="less", **more):
        row = {"case_id": case_id, "aspect": "output", "object": obj, "direction": direction,
               "strength": "changed", "at": "2026-05-01", "state": "new"}
        row.update(more)
        return self.store.save_judgment(row)


class _Answers:
    """A model that answers each call with the next of its answers - and
    keeps what it was asked."""

    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.asked = []

    def __call__(self, kind, system, content, max_tokens=4000, what=""):
        self.asked.append((kind, system, content))
        return self.answers.pop(0) if self.answers else {}


class TheSharedWordsTests(_Base):

    def test_a_term_added_is_on_trial_until_a_second_case_uses_it(self) -> None:
        tag = self.vocab.add("object", "accent colour on figures", "object:colour",
                             "one colour picks out the point")
        self.assertEqual(tag, "object:accent colour on figures")
        self.assertEqual(self.vocab.by_id()[tag]["state"], "trial")
        self.vocab.used([tag], "C-1")
        self.assertEqual(self.vocab.by_id()[tag]["state"], "trial")
        self.vocab.used([tag], "C-2")
        self.assertEqual(self.vocab.by_id()[tag]["state"], "kept")

    def test_no_term_without_a_parent_of_its_own_dimension(self) -> None:
        self.assertEqual(self.vocab.add("object", "anything", "deliverable:slides"), "")
        self.assertEqual(self.vocab.add("object", "anything", "object:no such"), "")

    def test_how_terms_stand_to_one_another(self) -> None:
        self.assertEqual(self.vocab.relation("deliverable:slides", "deliverable:slides"), "same")
        self.assertEqual(self.vocab.relation("deliverable:slides", "deliverable:visual material"),
                         "under")
        self.assertEqual(self.vocab.relation("deliverable:slides", "deliverable:poster"), "sibling")
        self.assertEqual(self.vocab.relation("deliverable:slides", "deliverable:email"), "")

    def test_a_merged_term_reads_as_what_it_became(self) -> None:
        one = self.vocab.add("object", "slide words", "object:amount of text")
        two = self.vocab.add("object", "text per slide", "object:amount of text")
        self.assertTrue(self.vocab.merge(one, two))
        self.assertEqual(self.vocab.resolve(one), two)
        self.assertFalse(self.vocab.merge("object:colour", two), "a fixed term never goes")

    def test_a_trial_term_is_folded_back_only_after_its_time_and_its_chances(self) -> None:
        tag = self.vocab.add("object", "rare thing", "object:colour")
        old = (datetime.now(timezone.utc) - timedelta(days=120)).isoformat()
        self.db.execute("UPDATE learn_terms SET created_at = ? WHERE id = ?", (old, tag))
        self.assertEqual(self.vocab.prune(first_learning=False), [], "too few chances yet")
        case_id = self.case("A grant talk")
        for _ in range(100):
            self.judgment(case_id, obj="object:colour")
        self.assertEqual(self.vocab.prune(first_learning=True), [],
                         "never while a place is read the first time")
        self.assertEqual(self.vocab.prune(first_learning=False), [tag])
        self.assertEqual(self.vocab.resolve(tag), "object:colour")


class WhatIsNeverSentTests(unittest.TestCase):

    def test_keys_and_passwords_go_and_paths_and_commits_stay(self) -> None:
        text = ("password = hunter2hunter2\nAPI_KEY=abcdef0123456789\n"
                "token: sk-abcdefghijklmnop1234\n"
                "C:/Users/someone/grant-2025/talk/defense_final.pptx at commit "
                "3f9a1c2b7d4e5f60718293a4b5c6d7e8f9012345")
        clean, removed = scrub(text)
        self.assertGreaterEqual(removed, 3)
        self.assertNotIn("hunter2hunter2", clean)
        self.assertNotIn("abcdef0123456789", clean)
        self.assertNotIn("sk-abcdefghijklmnop1234", clean)
        self.assertIn("grant-2025/talk/defense_final.pptx", clean)
        self.assertIn("3f9a1c2b7d4e5f60718293a4b5c6d7e8f9012345", clean)


class TheAgentsRecordsTests(unittest.TestCase):

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="records-"))

    def tearDown(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def _write(self, name, rows):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
        return path

    def test_claude_code_the_users_words_the_agents_edits_and_what_it_read(self) -> None:
        work = str(self.dir / "coastal-grant")
        path = self._write("claude/proj/s1.jsonl", [
            {"type": "user", "timestamp": "2026-05-01T10:00:00Z", "cwd": work,
             "message": {"role": "user", "content": "Make the budget slide a table."}},
            {"type": "user", "timestamp": "2026-05-01T10:00:01Z", "cwd": work,
             "message": {"role": "user", "content": "<system-reminder>not the user</system-reminder>"}},
            {"type": "assistant", "timestamp": "2026-05-01T10:01:00Z", "cwd": work,
             "message": {"role": "assistant", "content": [
                 {"type": "text", "text": "Done."},
                 {"type": "tool_use", "name": "Edit", "input": {
                     "file_path": work + "/talk/notes.md", "old_string": "a", "new_string": "| item | cost |"}},
                 {"type": "tool_use", "name": "Read", "input": {"file_path": work + "/budget.xlsx"}}]}},
            {"type": "user", "timestamp": "2026-05-01T10:01:01Z", "cwd": work,
             "message": {"role": "user", "content": [{"type": "tool_result", "content": "ok"}]}},
        ])
        session = records.read_session(path)
        self.assertEqual(session.tool, "claude")
        self.assertEqual(session.cwd, work)
        said = [turn.text for turn in session.turns if turn.role == "user"]
        self.assertEqual(said, ["Make the budget slide a table."])
        self.assertEqual(len(session.edits), 1)
        self.assertIn("| item | cost |", session.edits[0].added)
        self.assertTrue(any(one.endswith("budget.xlsx") for one in session.touched))

    def test_codex_its_directory_its_words_and_a_patch(self) -> None:
        work = str(self.dir / "motorcycle")
        patch = ("*** Begin Patch\n*** Update File: parts.md\n@@\n-old\n+carburettor rebuilt\n"
                 "*** End Patch")
        path = self._write("codex/2026/05/01/rollout-x.jsonl", [
            {"timestamp": "2026-05-01T09:00:00Z", "type": "session_meta",
             "payload": {"id": "abc", "cwd": work}},
            {"timestamp": "2026-05-01T09:00:01Z", "type": "response_item",
             "payload": {"type": "message", "role": "user",
                         "content": [{"type": "input_text", "text": "List the parts still missing."}]}},
            {"timestamp": "2026-05-01T09:00:02Z", "type": "response_item",
             "payload": {"type": "custom_tool_call", "name": "apply_patch", "input": patch}},
        ])
        session = records.read_session(path)
        self.assertEqual(session.tool, "codex")
        self.assertEqual(session.cwd, work)
        self.assertEqual([turn.text for turn in session.turns], ["List the parts still missing."])
        self.assertEqual(len(session.edits), 1)
        self.assertTrue(session.edits[0].file.endswith("parts.md"))
        self.assertEqual(session.edits[0].added, "carburettor rebuilt")
        self.assertFalse(session.by_program)

    def test_what_a_program_started_is_told_apart(self) -> None:
        work = str(self.dir / "motorcycle")
        person = self._write("claude/p/a.jsonl", [
            {"type": "user", "timestamp": "2026-05-01T10:00:00Z", "cwd": work,
             "entrypoint": "cli", "message": {"role": "user", "content": "Tidy the parts list."}}])
        program = self._write("claude/p/b.jsonl", [
            {"type": "user", "timestamp": "2026-05-01T10:00:00Z", "cwd": work,
             "entrypoint": "sdk-cli", "message": {"role": "user", "content": "Group these states."}}])
        exec_run = self._write("codex/2026/05/01/rollout-e.jsonl", [
            {"timestamp": "2026-05-01T09:00:00Z", "type": "session_meta",
             "payload": {"id": "e", "cwd": work, "originator": "codex_exec", "source": "exec"}}])
        tui = self._write("codex/2026/05/01/rollout-t.jsonl", [
            {"timestamp": "2026-05-01T09:00:00Z", "type": "session_meta",
             "payload": {"id": "t", "cwd": work, "originator": "codex-tui", "source": "vscode"}}])
        self.assertFalse(records.read_session(person).by_program)
        self.assertTrue(records.read_session(program).by_program)
        self.assertTrue(records.read_session(exec_run).by_program)
        self.assertFalse(records.read_session(tui).by_program)


class ThePlacesTests(unittest.TestCase):
    """WHERE IT READS: the user's own work alone (the user, 2026-11-22: "所有的learning只从user自己的
    work (就是开始存heartbeat 数据里的task)和对应directory的代码学习，不允许用户自己指定directory") - each
    Work project from the directories its tasks name, with the conversations that worked in them."""

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="places-"))
        self.app_data = self.dir / "agent-data"
        self.app_data.mkdir()
        self.project = self.dir / "work" / "coastal-grant"
        (self.project / "talk").mkdir(parents=True)
        (self.project / "README.md").write_text("A grant on coastal erosion.", encoding="utf-8")
        self.figures = self.dir / "work" / "erosion-figures"
        self.figures.mkdir(parents=True)
        (self.figures / "plot.py").write_text("print('the shoreline')\n", encoding="utf-8")
        (self.figures / "notes.txt").write_text("what the chat said", encoding="utf-8")
        (self.figures / "README.md").write_text("The erosion figures.", encoding="utf-8")
        self.config = _Config()
        self.places = Places(self.config, never=[self.app_data])
        self.db = Database(self.dir / "agent.db")
        # Never this computer's own rules for its agents.
        self._rules = mock.patch.object(records, "global_rule_files", lambda: [])
        self._rules.start()

    def tearDown(self) -> None:
        self._rules.stop()
        self.db.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def _state(self, *places, about="user", status="active", days_ago=0.0):
        """One of the user's states, resting on these places (its sources)."""
        at = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()
        self.db.execute("INSERT INTO states (id, title, about, status, created_at, updated_at, metadata) "
                        "VALUES (?, 'working', ?, ?, ?, ?, ?)",
                        (f"st_{abs(hash((places, about, status, days_ago)))}", about, status, at, at,
                         json.dumps({"sources": [str(one) for one in places]})))

    def test_on_by_default_every_12_hours_and_at_most_100_pieces(self) -> None:
        """The user, 2026-11-08: on by default; 2026-11-22: every 12 hours, no times of day."""
        from personalized_agent.common.config import schema
        from personalized_agent.learning.service import EVERY_HOURS
        from personalized_agent.learning.service import READS_PER_UPDATE
        self.assertTrue(schema.SCHEMA_BY_KEY["learning_auto_on"].default)
        self.assertNotIn("learning_times", schema.SCHEMA_BY_KEY)
        self.assertEqual(schema.SCHEMA_BY_KEY["learning_reads_per_update"].default, 100)
        self.assertEqual(READS_PER_UPDATE, 100, "read as its default")
        # NOTHING OF THE LEARNING TO SET (the user, 2026-11-23): its settings kept - an older file still loads -
        # but hidden.
        for key in ("learning_auto_on", "learning_daily_input_tokens", "learning_daily_output_tokens",
                    "learning_reads_per_update"):
            self.assertTrue(schema.SCHEMA_BY_KEY[key].hidden, key)
        self.assertEqual(EVERY_HOURS, 12)
        for gone in ("listed", "add", "remove", "set_excluded", "found_folders", "folders",
                     "index_roots", "record_tools", "default_places", "work_tab"):
            self.assertFalse(hasattr(self.places, gone), f"no place of the user's own: {gone}")

    def test_its_folders_are_where_their_own_states_rest(self) -> None:
        """The state heartbeat's projects and tasks went with the grouping (the user, 2026-11-28): the folders of the
        files the user's own states of the last days rest on."""
        self._state(self.project / "talk", self.figures / "plot.py", "https://example.org/coastal",
                    self.dir / "no such folder" / "a.csv", self.app_data)
        elsewhere = self.dir / "work" / "orchard"
        elsewhere.mkdir(parents=True)
        self._state(elsewhere, about="agent")
        self._state(elsewhere, status="retired")
        self._state(elsewhere, days_ago=40)
        [recent] = self.places.work_projects(self.db)
        self.assertEqual(recent["id"], "recent_work")
        self.assertEqual([Path(one) for one in recent["folders"]], [self.project, self.figures],
                         "a folder - up to its project's root, by its README - and a file's folder; never a page, "
                         "what is not there, the agent's own, a state of the agent's, a retired one, an old one")

    def test_a_folder_given_to_a_piece_of_work_is_one(self) -> None:
        self.db.execute("INSERT INTO work_folders (unit_id, path, added_at) VALUES ('work_1', ?, ?)",
                        (str(self.figures), datetime.now(timezone.utc).isoformat()))
        self.assertEqual([Path(one) for one in self.places.work_projects(self.db)[0]["folders"]], [self.figures])

    def test_a_unit_of_each_project_with_the_conversations_in_its_folders(self) -> None:
        from personalized_agent.learning.reading import UnitReader
        self._state(self.project)
        inside = records.Session(path="s1.jsonl", tool="claude", id="s1",
                                 cwd=str(self.project / "talk"), started="2026-05-01T09:00:00+00:00")
        inside.turns.append(records.Turn(datetime.now(timezone.utc).isoformat(), "user",
                                         "Shorter slides, please."))
        outside = records.Session(path="s2.jsonl", tool="codex", id="s2",
                                  cwd=str(self.dir / "elsewhere"))
        learning = Learning(self.db, self.config, None, self.dir / "data", never=[self.app_data])
        update_id = learning.store.save_update({"cutoff": datetime.now(timezone.utc).isoformat(),
                                                "by": "you", "state": "running", "plan": {}})
        reader = UnitReader(self.db, lambda *a, **k: {}, self.dir / "copies", learning.places,
                            learning.never)
        cutoff = datetime.now(timezone.utc).isoformat()
        plan = learning._plan(update_id, None, reader, [inside, outside], cutoff)
        units = [learning.store.unit(one["id"]) for one in plan["units"]]
        self.assertEqual([(one["kind"], one["title"]) for one in units],
                         [("work", "Recent work"), ("rules", "Rules for every agent")])
        self.assertEqual(units[0]["folders"], [str(self.project)])
        pieces, _marks = reader.pending(units[0], cutoff, [inside, outside])
        talk = [one for one in pieces if one.mark[0] == "sessions"]
        self.assertEqual([one.mark[1] for one in talk], ["s1.jsonl"],
                         "the conversation that worked in its folder, not the other")
        self.assertIn("Shorter slides, please.", talk[0].text)

    def test_the_rules_for_every_agent_with_no_record_folder_listed(self) -> None:
        rules = self.dir / "CLAUDE.md"
        rules.write_text("Always write tests first.", encoding="utf-8")
        learning = Learning(self.db, self.config, None, self.dir / "data", never=[self.app_data])
        update_id = learning.store.save_update({"cutoff": datetime.now(timezone.utc).isoformat(),
                                                "by": "you", "state": "running", "plan": {}})
        reader = UnitReader(self.db, lambda *a, **k: {}, self.dir / "copies", learning.places, [])
        with mock.patch.object(records, "global_rule_files", lambda: [rules]):
            learning._plan(update_id, None, reader, [], datetime.now(timezone.utc).isoformat())
        self.assertEqual(learning.store.unit("rules:global")["state"], "new",
                         "~/.claude/CLAUDE.md and AGENTS.md read, nothing listed for it")

    def test_no_local_index_folders_any_more(self) -> None:
        """The local index removed (the user, 2026-11-22: "remove it"): no folders of its own,
        nor the folders a project lists itself, which only it read."""
        listed = self.dir / "work" / "survey-data"
        listed.mkdir(parents=True)
        self._state(self.project)
        self.assertFalse(hasattr(self.places, "index_folders"))
        [project] = self.places.work_projects(self.db)
        self.assertEqual([Path(one) for one in project["folders"]], [self.project])
        self.assertNotIn("listed", project)

    def test_never_a_conversation_a_program_started_nor_one_in_passing_files(self) -> None:
        mine = records.Session(path="s1.jsonl", tool="claude", id="s1",
                               cwd=str(self.project))
        by_program = records.Session(path="s2.jsonl", tool="claude", id="s2",
                                     cwd=str(self.project), by_program=True)
        passing = records.Session(path="s3.jsonl", tool="claude", id="s3",
                                  cwd=str(_PASSING / "pa-copy" / "root" / "workspace"))
        with mock.patch.object(records, "all_sessions",
                               lambda tools=(): [mine, by_program, passing]):
            self.assertEqual([one.id for one in self.places.sessions()], ["s1"])

    def test_a_folder_brings_the_conversations_that_worked_in_it(self) -> None:
        inside = records.Session(path="a", tool="codex", id="a", cwd=str(self.dir),
                                 touched=[str(self.project / "README.md")])
        outside = records.Session(path="b", tool="codex", id="b", cwd=str(self.dir / "elsewhere"))
        found = self.places.sessions_in(self.project, [inside, outside])
        self.assertEqual([one.id for one in found], ["a"])


class TheNeverListTests(_Base):
    """THE NEVER LIST, KEPT (learning/never.py; moved from the learning list's tests, the list gone
    2026-11-22): a lesson turned off, or deleted - and then never read nor searched again."""

    def _learning(self):
        learning = Learning(self.db, _Config(), None, self.dir / "data")
        learning.places.sessions = lambda *a, **k: []
        return learning

    def _learned(self, unit_id, kind="place", folder="/home/sam/orchard"):
        self.store.save_unit({"id": unit_id, "kind": kind, "key": folder, "title": "orchard",
                              "folders": [folder], "marks": {}, "state": "read",
                              "first_read": "2026-01-01"})
        cases = [self.store.save_case({"unit_id": unit_id, "title": f"Plan {n}"}) for n in (1, 2)]
        ids = [self.store.save_judgment({"case_id": case, "aspect": "output",
                                         "object": "object:length", "direction": "short",
                                         "strength": "changed", "state": "linked"})
               for case in cases]
        rid = self.store.save_reason({"statement": "Plans stay short", "source": "inferred",
                                      "state": "active", "condition": {"text": "plans"}})
        for one in ids:
            self.store.link(rid, one, "supports")
        Reasons(self.db, lambda *a, **k: {}).rescore(rid)
        return cases, rid

    def test_turned_off_nothing_of_it_given_and_not_read(self) -> None:
        cases, rid = self._learned("place:orchard")
        learning = self._learning()
        self.assertTrue(Finder(self.db)._giveable(self.store.reason(rid)))
        learning.set_active("place:orchard", False)
        finder = Finder(self.db)
        self.assertEqual(finder.out(), set(cases))
        self.assertFalse(finder._giveable(self.store.reason(rid)), "its reasons rest on nothing given")
        learning.set_active("place:orchard", True)
        self.assertTrue(Finder(self.db)._giveable(self.store.reason(rid)))

    def test_deleted_for_good_and_on_the_never_list(self) -> None:
        cases, rid = self._learned("place:orchard")
        learning = self._learning()
        learning.delete("place:orchard")
        self.assertIsNone(self.store.unit("place:orchard"))
        self.assertEqual([one for one in self.store.cases() if one["id"] in cases], [])
        self.assertIsNone(self.store.reason(rid), "a reason with nothing left to rest on goes")
        self.assertTrue(learning.never_list.on_never("/home/sam/orchard/rows"))
        names = [one["title"] for one in learning.lessons()["never"]]
        self.assertIn("/home/sam/orchard", names)

    def test_a_deleted_project_its_folders_never_read_nor_searched(self) -> None:
        folder = self.dir / "work" / "orchard"
        folder.mkdir(parents=True)
        (folder / "README.md").write_text("The orchard.", encoding="utf-8")   # its own root, wherever the test runs
        now = datetime.now(timezone.utc).isoformat()
        self.db.execute("INSERT INTO states (id, title, created_at, updated_at, metadata) VALUES "
                        "('st_1', 'pruning', ?, ?, ?)", (now, now, json.dumps({"sources": [str(folder)]})))
        learning = self._learning()
        self.assertEqual(learning.places.work_projects(self.db)[0]["folders"], [str(folder)])
        from personalized_agent.learning.service import _unit_id
        unit_id = _unit_id("work", "p1")
        self.store.save_unit({"id": unit_id, "kind": "work", "key": "p1", "title": "Orchard",
                              "folders": [str(folder)], "marks": {}, "state": "read"})
        learning.delete(unit_id)
        self.assertTrue(learning.never_list.unit_never(unit_id))
        self.assertTrue(learning.never_list.on_never(str(folder)))
        self.assertEqual(learning.places.work_projects(self.db)[0]["folders"], [],
                         "its folders not read")

    def test_what_the_learning_list_brought_is_given_no_more(self) -> None:
        """The learning list gone (2026-11-22): what its items brought - someone else's work among
        it - is held back whole, kept as it was; nothing of an item is read."""
        from personalized_agent.learning.reading import UnitReader
        self.store.save_unit({"id": "item:L-1", "kind": "item", "key": "L-1", "title": "A guide",
                              "folders": [str(self.dir)], "marks": {}, "state": "read"})
        case = self.store.save_case({"unit_id": "item:L-1", "title": "The writing guide"})
        orphan = self.store.save_case({"unit_id": "item:L-2", "title": "A page gone"})
        self.assertEqual(Finder(self.db).out(), {case, orphan})
        reader = UnitReader(self.db, lambda *a, **k: {}, self.dir / "copies", Places(_Config()), [])
        self.assertEqual(reader.pending(self.store.unit("item:L-1"),
                                        datetime.now(timezone.utc).isoformat(), [])[0], [])
        self.assertNotIn("item:L-1", [one["id"] for one in self._learning().lessons()["yours"]])


class CoverageTests(_Base):

    def test_covered_near_unknown_outside_and_excepted(self) -> None:
        terms = self.vocab.by_id()
        condition = {"dims": {"deliverable": ["deliverable:visual material"],
                              "presentation": ["presentation:presented in person"]},
                     "excluded": {"purpose": ["purpose:examine together"]}}
        job = {"deliverable": ["deliverable:slides"],
               "presentation": ["presentation:presented in person"],
               "purpose": ["purpose:persuade or defend"]}
        self.assertEqual(coverage(condition, job, self.vocab, terms)[0], "covered")
        self.assertEqual(coverage(condition, dict(job, purpose=["purpose:examine together"]),
                                  self.vocab, terms)[0], "outside")
        self.assertEqual(coverage(condition, {"deliverable": ["deliverable:slides"]},
                                  self.vocab, terms)[0], "unknown")
        narrow = {"dims": {"deliverable": ["deliverable:slides"]}}
        self.assertEqual(coverage(narrow, {"deliverable": ["deliverable:poster"]},
                                  self.vocab, terms)[0], "near")
        self.assertEqual(coverage(narrow, {"deliverable": ["deliverable:email"]},
                                  self.vocab, terms)[0], "outside")

    def test_a_condition_is_widened_to_hold_for_its_own_cases(self) -> None:
        terms = self.vocab.by_id()
        condition = {"dims": {"deliverable": ["deliverable:slides"]}}
        widened = fits_its_cases(condition, [{"deliverable": ["deliverable:slides"]},
                                             {"deliverable": ["deliverable:poster"]}],
                                 self.vocab, terms)
        self.assertEqual(widened["dims"]["deliverable"], ["deliverable:visual material"])


class ReadingTests(_Base):

    def setUp(self) -> None:
        super().setUp()
        self.folder = self.dir / "coastal-grant"
        self.folder.mkdir()
        (self.folder / "notes.md").write_text("# Talk\nthree paragraphs of text\n", encoding="utf-8")
        self.unit = {"id": "place:1", "kind": "place", "key": str(self.folder),
                     "title": "Coastal grant", "folders": [str(self.folder)], "marks": {}}
        self.store.save_unit(self.unit)

    def _reader(self, ask):
        return UnitReader(self.db, ask, self.dir / "copies", Places(_Config()), never=[])

    def test_only_the_users_judgments_kept_their_words_only_where_shown(self) -> None:
        answer = {
            "cases": [{"ref": "new1", "title": "Grant defence slides",
                       "facets": {"deliverable": ["deliverable:slides"],
                                  "audience": ["reviewers"]},
                       "looks_like": "Twelve pages, one figure each.",
                       "locations": [{"path": str(self.folder / "notes.md"), "what": "notes"}]}],
            "judgments": [
                {"case": "new1", "aspect": "output", "object": "object:amount of text",
                 "direction": "one sentence a page", "said": "three paragraphs",
                 "by": "user", "strength": "changed", "at": "2026-05-01"},
                {"case": "new1", "aspect": "output", "object": "object:colour",
                 "direction": "blue", "by": "agent", "strength": "accepted"},
                {"case": "new1", "aspect": "habit", "object": "object:tools used",
                 "direction": "outline first", "said": "words never shown",
                 "by": "user", "strength": "written", "refs": ["notes.txt"]}],
            "new_terms": []}
        reader = self._reader(_Answers(answer))
        pieces, marks = reader.pending(self.unit, datetime.now(timezone.utc).isoformat(), [])
        report = reader.read(self.unit, pieces, marks)
        self.assertEqual(report["judgments"], 2)
        self.assertEqual(report["left_agent"], 1)
        case = self.store.cases("place:1")[0]
        self.assertEqual(case["facets"]["deliverable"], ["deliverable:slides"])
        self.assertEqual(case["facets"]["audience"], ["audience:reviewers"])
        rows = {row["object"]: row for row in self.store.judgments_of(case["id"])}
        self.assertEqual(rows["object:amount of text"]["said"], "three paragraphs")
        habit = rows["object:tools used"]
        self.assertEqual(habit["said"], "", "a quote not in what was read is not the user's")
        self.assertNotEqual(habit["strength"], "written", "written only on a rule file")

    def test_a_change_the_agent_made_is_marked_as_the_agents(self) -> None:
        reader = self._reader(_Answers({"cases": [], "judgments": []}))
        pieces, marks = reader.pending(self.unit, datetime.now(timezone.utc).isoformat(), [])
        reader.read(self.unit, pieces, marks)
        self.unit = self.store.unit("place:1")
        self.unit["first_read"] = "2026-05-01"
        self.store.save_unit(self.unit)
        (self.folder / "notes.md").write_text(
            "# Talk\none sentence, by the user\n| item | cost |\n", encoding="utf-8")
        edit = records.Session(path="s", tool="claude", id="s", cwd=str(self.folder),
                               edits=[records.Edit("2026-05-02T00:00:00Z",
                                                   str(self.folder / "notes.md"),
                                                   "| item | cost |")])
        with mock.patch.object(Places, "sessions_in", lambda self, folder, sessions=None: [edit]):
            pieces, _marks = reader.pending(self.unit, datetime.now(timezone.utc).isoformat(), [edit])
        changed = "\n".join(piece.text for piece in pieces)
        self.assertIn("+[AGENT] | item | cost |", changed)
        self.assertIn("+[USER] one sentence, by the user", changed)

    # -- what counts as a rule the user wrote, and as what an agent noted --------
    def _strengths(self, judgments, sessions=()):
        """Read the unit once, the model answering with these judgments;
        the strength kept for each, by what it says."""
        answer = {"cases": [{"ref": "new1", "title": "Coastal grant code"}],
                  "judgments": [dict({"case": "new1", "aspect": "habit",
                                      "object": "object:steps of the work", "by": "user",
                                      "at": "2026-05-01"}, **one) for one in judgments]}
        reader = self._reader(_Answers(answer))
        with mock.patch.object(Places, "sessions_in",
                               lambda self, folder, given=None: list(sessions)):
            pieces, marks = reader.pending(self.unit, datetime.now(timezone.utc).isoformat(),
                                           list(sessions))
            reader.read(self.unit, pieces, marks)
        case = self.store.cases("place:1")[0]
        return {row["direction"]: row["strength"] for row in self.store.judgments_of(case["id"])}

    def _stamp(self, minutes):
        return (datetime.now(timezone.utc) - timedelta(days=1)
                + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def test_a_readme_is_no_rules_file(self) -> None:
        (self.folder / "README.md").write_text("Always use tabs.\n", encoding="utf-8")
        said = self._strengths([{"direction": "tabs", "said": "Always use tabs.",
                                 "strength": "written", "refs": ["README.md"]}])
        self.assertEqual(said["tabs"], "accepted")

    def test_what_init_made_is_not_the_users_and_a_line_they_added_is(self) -> None:
        made = "Use pytest for the tests.\nKeep functions short.\n"
        (self.folder / "CLAUDE.md").write_text(made + "Never push without asking.\n",
                                               encoding="utf-8")
        init = records.Session(path=str(self.dir / "s.jsonl"), tool="claude", id="s",
                               cwd=str(self.folder), commands=[(self._stamp(0), "/init")],
                               edits=[records.Edit(self._stamp(1), str(self.folder / "CLAUDE.md"),
                                                   made)])
        said = self._strengths([
            {"direction": "short functions", "said": "Keep functions short.",
             "strength": "written", "refs": ["CLAUDE.md"]},
            {"direction": "ask before pushing", "said": "Never push without asking.",
             "strength": "written", "refs": ["CLAUDE.md"]}], [init])
        self.assertEqual(said["short functions"], "accepted", "the agent's /init wrote it")
        self.assertEqual(said["ask before pushing"], "written", "the user added it")

    def test_a_rules_file_no_one_is_known_to_have_written_is_not_the_users(self) -> None:
        (self.folder / "AGENTS.md").write_text("Answer in English.\n", encoding="utf-8")
        said = self._strengths([{"direction": "english", "said": "Answer in English.",
                                 "strength": "written", "refs": ["AGENTS.md"]}])
        self.assertEqual(said["english"], "accepted")

    def test_a_memory_is_what_the_agent_noted_only_with_the_users_words_it_came_from(self) -> None:
        project = self.dir / "claude" / "coastal"
        memory = project / "memory" / "slides.md"
        memory.parent.mkdir(parents=True)
        memory.write_text("No emojis in slides.\n", encoding="utf-8")
        bare = records.Session(path=str(project / "s1.jsonl"), tool="claude", id="s1",
                               cwd=str(self.folder))
        said = self._strengths([{"direction": "no emojis", "strength": "noted",
                                 "refs": [str(memory)]}], [bare])
        self.assertEqual(said["no emojis"], "approved", "where it came from is not found")
        self.tearDown()
        self.setUp()
        project = self.dir / "claude" / "coastal"
        memory = project / "memory" / "slides.md"
        memory.parent.mkdir(parents=True)
        memory.write_text("No emojis in slides.\n", encoding="utf-8")
        told = records.Session(
            path=str(project / "s1.jsonl"), tool="claude", id="s1", cwd=str(self.folder),
            turns=[records.Turn(self._stamp(0), "user", "Please never put emojis in my slides.")],
            edits=[records.Edit(self._stamp(1), str(memory), "No emojis in slides.")])
        said = self._strengths([{"direction": "no emojis", "strength": "noted",
                                 "refs": [str(memory)]}], [told])
        self.assertEqual(said["no emojis"], "noted")

    def test_looking_ahead_keeps_no_copy(self) -> None:
        reader = self._reader(_Answers())
        reader.dry = True
        reader.pending(self.unit, datetime.now(timezone.utc).isoformat(), [])
        self.assertFalse((self.dir / "copies").exists() and any((self.dir / "copies").iterdir()))

    # -- the token savings the user approved, 2026-11-11 ---------------------------------
    def _git(self, *args, hours_ago=None):
        env = None
        if hours_ago is not None:
            at = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).strftime(
                "%Y-%m-%dT%H:%M:%S+00:00")
            env = dict(os.environ, GIT_AUTHOR_DATE=at, GIT_COMMITTER_DATE=at)
        return subprocess.run(["git", "-C", str(self.folder), *args], capture_output=True,
                              text=True, check=True, env=env)

    def test_the_commit_already_seen_is_no_new_piece(self) -> None:
        """--since took in the commit at the mark: every unit with git was read again, every
        update, for nothing."""
        if not shutil.which("git"):
            self.skipTest("no git here")
        self._git("init", "-q")
        self._git("config", "user.email", "tide@example.com")
        self._git("config", "user.name", "Tide Keeper")
        self._git("add", "notes.md")
        self._git("commit", "-q", "-m", "First notes on the dunes", hours_ago=3)
        reader = self._reader(_Answers({"cases": [], "judgments": []}))
        cutoff = datetime.now(timezone.utc).isoformat()
        pieces, marks = reader.pending(self.unit, cutoff, [])
        self.assertTrue([one for one in pieces if one.mark[0] == "git"], "the first commit")
        reader.read(self.unit, pieces, marks)
        self.unit = self.store.unit("place:1")
        self.unit["first_read"] = cutoff
        self.store.save_unit(self.unit)
        pieces, _marks = reader.pending(self.unit, datetime.now(timezone.utc).isoformat(), [])
        self.assertEqual([one for one in pieces if one.mark[0] == "git"], [],
                         "the commit already seen is nothing new")
        (self.folder / "notes.md").write_text("# Talk\ntwo paragraphs\n", encoding="utf-8")
        self._git("commit", "-q", "-am", "Shorter notes on the dunes", hours_ago=1)
        pieces, _marks = reader.pending(self.unit, datetime.now(timezone.utc).isoformat(), [])
        commits = [one.text for one in pieces if one.mark[0] == "git"]
        self.assertEqual(len(commits), 1)
        self.assertIn("Shorter notes on the dunes", commits[0])
        self.assertNotIn("First notes on the dunes", commits[0])

    def test_a_little_new_waits_and_some_things_never(self) -> None:
        from personalized_agent.learning import reading
        from personalized_agent.learning.reading import Piece, waits
        cutoff = datetime.now(timezone.utc)

        def piece(chars, days, kind="sessions", rule=None):
            return Piece((cutoff - timedelta(days=days)).isoformat(), "x" * chars,
                         (kind, "k", "v"), rule)
        read_before = {"id": "place:1", "kind": "place", "first_read": "2026-05-01", "marks": {}}
        now = cutoff.isoformat()
        self.assertTrue(waits(read_before, [piece(800, 1), piece(800, 0.5)], now))
        self.assertFalse(waits(read_before, [piece(1200, 1), piece(900, 0.5)], now),
                         "counted together, it is enough")
        self.assertFalse(waits(read_before, [piece(100, reading.WAIT_DAYS + 0.1), piece(100, 0)],
                               now), "the oldest of it has waited long enough")
        self.assertFalse(waits(dict(read_before, marks={"waiting_since": (
            cutoff - timedelta(days=reading.WAIT_DAYS)).isoformat()}), [piece(100, 0)], now),
            "it has waited since then")
        self.assertFalse(waits(dict(read_before, first_read=""), [piece(100, 0)], now),
                         "a first read, at once")
        self.assertFalse(waits(dict(read_before, kind="rules"), [piece(100, 0)], now))
        self.assertFalse(waits(read_before, [piece(100, 0, "rules", {"kind": "rule",
                                                                     "path": "CLAUDE.md"})], now),
                         "the user's rules for the agents, at once")
        self.assertTrue(waits(read_before, [piece(100, 0, "rules", {"kind": "memory",
                                                                    "path": "m.md"})], now))
        self.assertFalse(waits(read_before, [], now), "nothing: nothing to wait for")

    def test_a_continued_case_says_only_what_changed_and_keeps_the_rest(self) -> None:
        self.assertIn("ONLY what changed", reading_prompts()[0])
        self.assertIn("ONLY what this pattern changes", reading_prompts()[1])
        case_id = self.store.save_case({
            "unit_id": "place:1", "title": "Grant defence slides",
            "facets": {"deliverable": ["deliverable:slides"]}, "looks_like": "Twelve pages.",
            "how_made": "Drafted in the editor.", "items": ["the budget page"],
            "locations": [{"path": "slides.pptx", "what": "final", "at": "2026-05-01"}]})
        answer = {"cases": [{"ref": case_id, "items": ["the map"],
                             "version": {"at": "2026-05-03", "what": "a map added"}},
                            {"ref": "C-00000000", "items": ["nothing kept"]}],
                  "judgments": [{"case": case_id, "aspect": "output", "object": "object:colour",
                                 "direction": "grey", "by": "user", "strength": "changed"}]}
        reader = self._reader(_Answers(answer))
        pieces, marks = reader.pending(self.unit, datetime.now(timezone.utc).isoformat(), [])
        reader.read(self.unit, pieces, marks)
        case = self.store.case(case_id)
        self.assertEqual(case["title"], "Grant defence slides")
        self.assertEqual(case["facets"], {"deliverable": ["deliverable:slides"]})
        self.assertEqual((case["looks_like"], case["how_made"]), ("Twelve pages.",
                                                                  "Drafted in the editor."))
        self.assertEqual(case["items"], ["the budget page", "the map"])
        self.assertEqual(len(case["locations"]), 1)
        self.assertEqual(case["versions"][-1]["what"], "a map added")
        self.assertEqual(len(self.store.cases("place:1")), 1, "an id that is no case makes none")
        self.assertEqual(len(self.store.judgments_of(case_id)), 1)

    def test_the_word_list_is_in_the_fixed_instructions_the_same_each_time(self) -> None:
        ask = _Answers({"cases": [], "judgments": []}, {"cases": [], "judgments": []})
        reader = self._reader(ask)
        pieces, marks = reader.pending(self.unit, datetime.now(timezone.utc).isoformat(), [])
        reader.read(self.unit, pieces, marks)
        reader._ask_part(self.unit, ["THE UNIT: Coastal grant"], pieces)
        (_k, first, text), (_k2, second, _text2) = ask.asked
        listing = self.vocab.listing(["deliverable", "audience", "presentation", "purpose",
                                      "environment", "object"])
        self.assertTrue(first.endswith("THE WORD LIST:\n" + listing))
        self.assertNotIn("THE WORD LIST", text)
        self.assertNotIn("deliverable:slides", text)
        self.assertEqual(first, second, "the same words, the same text, byte for byte")


class ReasonsTests(_Base):

    def _reason(self, judgments, **more):
        row = {"statement": "When you present in person, the audience should listen to you.",
               "source": "stated", "aspect": "output", "state": "active",
               "condition": {"dims": {"presentation": ["presentation:presented in person"]},
                             "text": "presented in person"},
               "objects": ["object:amount of text"], "predictions": [], "history": []}
        row.update(more)
        rid = self.store.save_reason(row)
        for jid in judgments:
            self.store.link(rid, jid, "supports")
        return rid

    def test_a_judgment_explained_is_linked_and_one_explained_by_none_goes_to_the_pool(self) -> None:
        case = self.case("Defence slides", presentation=["presentation:presented in person"])
        old = self.judgment(case)
        rid = self._reason([old])
        new, lone = self.judgment(case), self.judgment(case, obj="object:colour", direction="grey")
        ask = _Answers({"judgments": [{"id": new, "explained_by": [{"reason": rid, "predicted": True}]},
                                      {"id": lone}]}, {"judgments": [{"id": lone}]})
        Reasons(self.db, ask).explain([self.store.judgment(new), self.store.judgment(lone)])
        self.assertEqual(self.store.judgment(new)["state"], "linked")
        self.assertEqual(self.store.judgment(lone)["state"], "pool")
        link = [one for one in self.store.links_of_reason(rid) if one["judgment_id"] == new][0]
        self.assertTrue(link["predicted"])

    def test_a_rewrite_that_loses_the_users_own_words_is_refused_and_then_a_rival(self) -> None:
        case = self.case("Lecture slides", presentation=["presentation:presented in person"])
        said = self.judgment(case, said="No paragraphs, I'll say it when I present")
        rid = self._reason([said])
        conflict = self.judgment(case, direction="more", at="2026-06-01")
        rewrite = {"choice": "c", "why": "narrower",
                   "rewrite": {"statement": "Reviewers want little text.", "aspect": "output",
                               "condition": {"dims": {}, "text": "for reviewers"},
                               "objects": ["object:amount of text"], "predictions": [],
                               "fails_when": "never for students"}}
        verdicts = {"judgments": {said: "no", conflict: "yes"}}
        ask = _Answers(rewrite, verdicts, rewrite, verdicts)
        done = Reasons(self.db, ask).revise(rid, [conflict])
        self.assertEqual(done, "rival")
        reason = self.store.reason(rid)
        self.assertEqual(reason["state"], "competing")
        self.assertTrue(reason["rival"])
        self.assertIn("the user's own words", ask.asked[2][1], "told why it was refused")
        # The word list in the fixed instructions, not the call's own text (2026-11-11).
        self.assertIn("THE WORD LIST:", ask.asked[0][1])
        self.assertNotIn("THE WORD LIST", ask.asked[0][2])

    def test_a_change_over_time_cannot_set_aside_what_came_after_it(self) -> None:
        case = self.case("Lecture slides", presentation=["presentation:presented in person"])
        early = self.judgment(case, at="2025-01-01")
        late = self.judgment(case, at="2026-03-01")
        rid = self._reason([early, late], source="inferred")
        conflict = self.judgment(case, direction="more", at="2026-06-01")
        answer = {"choice": "e", "change_at": "2026-02-01", "set_aside": [early, late],
                  "rewrite": {"statement": "Now full text.", "aspect": "output",
                              "condition": {"text": "always"}, "objects": [],
                              "predictions": [], "fails_when": "a talk"}}
        reasons = Reasons(self.db, _Answers())
        ok, why = reasons._rewrite(self.store.reason(rid), [self.store.judgment(conflict)],
                                   answer, "e", "changed")
        self.assertFalse(ok)
        self.assertIn(late, why)

    def test_a_new_reason_needs_two_judgments_or_the_users_word_and_a_way_to_fail(self) -> None:
        case = self.case("Report", deliverable=["deliverable:report"])
        one, two = self.judgment(case, state="pool"), self.judgment(case, state="pool")
        reason = {"statement": "Reviewers must find the point in seconds.", "aspect": "output",
                  "condition": {"dims": {}, "text": "read by reviewers"},
                  "objects": ["object:structure and order"], "predictions": []}
        ask = _Answers({"reasons": [dict(reason, explains=[one])]},
                       {"reasons": [dict(reason, explains=[one, two])]},
                       {"reasons": [dict(reason, explains=[one, two], fails_when="a novel")]})
        reasons = Reasons(self.db, ask)
        def forget():
            # The same pool and reasons are not asked again (2026-11-11): forgotten, to ask anew.
            self.db.execute("DELETE FROM kv WHERE key = ?", (rs.ABDUCE_SEEN,))
        reasons.abduce()
        self.assertEqual(self.store.reasons(), [], "one judgment, not the user's own word")
        forget()
        reasons.abduce()
        self.assertEqual(self.store.reasons(), [], "no way to fail: not kept")
        forget()
        reasons.abduce()
        kept = self.store.reasons()
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["source"], "inferred")

    def test_active_on_a_written_rule_two_changed_cases_or_three_let_stand(self) -> None:
        enough = Reasons._enough
        self.assertTrue(enough([{"strength": "written", "case_id": "a"}]))
        self.assertFalse(enough([{"strength": "changed", "case_id": "a"}]))
        self.assertTrue(enough([{"strength": "changed", "case_id": "a"},
                                {"strength": "approved", "case_id": "b"}]))
        self.assertFalse(enough([{"strength": "accepted", "case_id": c} for c in "ab"]))
        self.assertTrue(enough([{"strength": "accepted", "case_id": c} for c in "abc"]))

    # -- the token savings the user approved, 2026-11-11 ---------------------------------
    def _work(self, title, obj="object:amount of text", **facets):
        return self.judgment(self.case(title, **facets), obj=obj, state="linked")

    def _answer(self, person, kind="notifications", obj="object:interruptions"):
        """The user's answer to what their agent told them, about `person` (made up)."""
        evidence = f"evi-{kind}-{len(self.store.cases())}"
        self.db.execute("INSERT INTO lesson_evidence (id, kind, at, action, summary, features) "
                        "VALUES (?, ?, '2026-10-01T00:00:00+00:00', 'delete', 'told', ?)",
                        (evidence, kind, json.dumps({"person": person})))
        case = self.store.save_case({"unit_id": "lessons", "title": f"{kind}: reminders", "facets": {
            "deliverable": ["deliverable:notification"], "audience": ["audience:self"],
            "presentation": ["presentation:read alone"]}})
        return self.store.save_judgment({"case_id": case, "aspect": "attention", "object": obj,
                                         "direction": "not wanted", "strength": "changed",
                                         "at": "2026-10-01", "state": "linked", "refs": [evidence]})

    SLIDES = {"deliverable": ["deliverable:slides"], "audience": ["audience:reviewers"],
              "presentation": ["presentation:presented in person"]}

    def test_abduce_is_shown_the_reasons_that_match_and_the_rest_only_with_room_left(self) -> None:
        """The user: "一个是基于情景，一个是基于人，一个是基于类型 ... 三个type找match"."""
        all_three = self._reason([self._work("Defence slides", **self.SLIDES)],
                                 statement="Reviewers listen, they do not read.")
        two = self._reason([self._work("A report", deliverable=["deliverable:report"])],
                           statement="Reports are short.")
        none = self._reason([self._answer("Ada Quill")], statement="No reminders at night.",
                            objects=["object:interruptions"])
        for _ in range(2):
            self.judgment(self.case("Lecture slides", **self.SLIDES), state="pool")
        ask = _Answers({"belongs": [], "reasons": []}, {"belongs": [], "reasons": []})
        with mock.patch.object(rs, "ABDUCE_PER_JUDGMENT", 2):
            Reasons(self.db, ask).abduce()
        _kind, system, text = ask.asked[0]
        shown = text.split("REASONS KEPT:")[1]
        self.assertIn(all_three, shown)
        self.assertIn(two, shown)
        self.assertNotIn(none, shown, "it matches on no kind, and there is no room left")
        self.assertLess(shown.index(all_three), shown.index(two), "three kinds before two")
        self.assertIn("THE WORD LIST:", system, "the word list in the fixed instructions")
        self.assertNotIn("THE WORD LIST", text)
        # With room left, the one that matches on none comes too, after the rest.
        self.db.execute("DELETE FROM kv WHERE key = ?", (rs.ABDUCE_SEEN,))
        Reasons(self.db, ask).abduce()
        shown = ask.asked[1][2].split("REASONS KEPT:")[1]
        self.assertLess(shown.index(two), shown.index(none))

    def test_across_is_shown_the_answers_reasons_and_what_they_meet_elsewhere(self) -> None:
        theirs = self._reason([self._answer("Ada Quill")], statement="Nothing of Ada's at night.",
                              objects=["object:interruptions"], aspect="attention")
        same_person = self._reason(
            [self._answer("Ada Quill", kind="recommendations", obj="object:what is recommended")],
            statement="Ada's papers are worth reading.", objects=["object:what is recommended"])
        same_type = self._reason([self._work("Writing days", obj="object:interruptions")],
                                 statement="No calls while writing.",
                                 objects=["object:interruptions"])
        unrelated = self._reason([self._work("Poster", obj="object:colour",
                                             audience=["audience:collaborators"])],
                                 statement="Posters in two colours.", objects=["object:colour"])
        tags, _of_judgment = Reasons(self.db, _Answers())._tags()
        self.assertIn("person:ada quill", tags[same_person][rs.PEOPLE])
        ask = _Answers({"motives": []})
        with mock.patch.object(rs, "ACROSS_REASONS_MOST", 3):
            Reasons(self.db, ask).across({"notifications"})
        text = ask.asked[0][2]
        for kept in (theirs, same_person, same_type):
            self.assertIn(kept, text)
        self.assertNotIn(unrelated, text, "of another context, and shares neither people nor type")

    def test_nothing_new_nothing_asked_again(self) -> None:
        case = self.case("Report", deliverable=["deliverable:report"])
        self.judgment(case, state="pool")
        self.judgment(case, state="pool")
        ask = _Answers({"belongs": [], "reasons": []})
        Reasons(self.db, ask).run(False)
        self.assertEqual(len(ask.asked), 1, "the pool, once")
        report = Reasons(self.db, ask).run(False)
        self.assertEqual(len(ask.asked), 1, "nothing changed: nothing asked")
        self.assertIn("nothing new", report["unchanged"])
        reasons = Reasons(self.db, ask)
        reasons.abduce()
        self.assertEqual(len(ask.asked), 1, "nor ABDUCE on its own")
        self.assertEqual(reasons.report["abduce_unchanged"], 1)
        self.judgment(case, state="pool")
        Reasons(self.db, ask).run(False)
        self.assertEqual(len(ask.asked), 2, "a judgment more in the pool: asked")

    def test_the_words_are_asked_about_again_only_where_they_changed(self) -> None:
        for term, definition in (("slide titles", "the title of each slide"),
                                 ("headings", "the heading of a section")):
            self.vocab.add("object", term, "object:wording and tone", definition)
        case = self.case("Report")
        for _ in range(61):
            self.judgment(case, obj="object:numbers and units", state="linked")
        ask = _Answers(*[{"same": [], "terms": [], "judgments": {}}] * 6)
        reasons = Reasons(self.db, ask)

        def asked(prompt):
            return len([one for one in ask.asked if one[1] == prompt])
        reasons.tend_terms(False)
        self.assertEqual((asked(rs.TERMS_PROMPT), asked(rs.SPLIT_PROMPT)), (1, 1))
        reasons.tend_terms(False)
        self.assertEqual((asked(rs.TERMS_PROMPT), asked(rs.SPLIT_PROMPT)), (1, 1),
                         "the same children, the same judgments: not asked")
        self.vocab.add("object", "captions", "object:wording and tone", "a figure's caption")
        self.judgment(case, obj="object:numbers and units", state="linked")
        reasons.tend_terms(False)
        self.assertEqual((asked(rs.TERMS_PROMPT), asked(rs.SPLIT_PROMPT)), (2, 2))

    def test_two_reasons_found_not_the_same_are_not_asked_again_while_unchanged(self) -> None:
        shared = [self._work("Report") for _ in range(2)]
        self._reason(shared, statement="Reports are short.")
        two = self._reason(shared, statement="Reviewers skim.")
        ask = _Answers({"same": False}, {"same": False})
        reasons = Reasons(self.db, ask)
        reasons.merge_same(None)
        reasons.merge_same(None)
        self.assertEqual(len(ask.asked), 1)
        self.assertEqual(reasons.report["same_unchanged"], 1)
        reason = self.store.reason(two)
        reason["statement"] = "Reviewers skim, then read the summary."
        self.store.save_reason(reason)
        reasons.merge_same(None)
        self.assertEqual(len(ask.asked), 2, "said anew: asked again")

    def test_a_first_learning_asks_only_the_pairs_with_something_new(self) -> None:
        shared = [self._work("Report") for _ in range(2)]
        self._reason(shared, statement="Reports are short.")
        self._reason(shared, statement="Reviewers skim.")
        self.db.execute("INSERT OR REPLACE INTO kv (key, value) VALUES (?, ?)",
                        (rs.MERGED_ALL, "2026-11-07"))
        ask = _Answers()
        Reasons(self.db, ask).run(True)
        self.assertEqual([one for one in ask.asked if one[1] == rs.SAME_PROMPT], [])


class TheClockTests(_Base):
    """EVERY 12 HOURS (the user, 2026-11-22: "你之前的learning是个loop吗，每天一次这样？现在改成每12h
    一次"): an update starts once the last one ended 12 hours ago - none yet: at once."""

    def setUp(self) -> None:
        super().setUp()
        self.config = _Config()
        self.learning = Learning(self.db, self.config, None, self.dir / "data")
        self.started = []
        self.learning._start = lambda update_id: self.started.append(update_id)
        # Started is going: the clock does not start it again.
        self.learning.running = lambda: bool(self.started)

    def _ended(self, hours_ago, state="done"):
        at = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()
        return self.store.save_update({"cutoff": at, "by": "schedule", "state": state, "plan": {},
                                       "started_at": at, "finished_at": at})

    def test_no_switch_stops_it(self) -> None:
        # NOTHING OF IT TO SET (the user, 2026-11-23: "没有需要用户设置的地方"): its own switch, off from before, is
        # read as its default - on.
        self.config.set("learning_auto_on", False)
        self.assertTrue(self.learning.auto_on())
        self.assertNotEqual(self.learning.status()["next"], "")
        # LEARNING LOSES ITS OLD SWITCH (the user, 2026-11-22, the redesign's section 40: learning cannot be turned
        # off): the Work learning module's setting, off, is read as on.
        self.config.set("module_experience_enabled", False)
        self.assertTrue(self.learning.clock_on())
        self.learning.look()
        self.assertEqual(len(self.started), 1, "it learns by itself all the same")

    def test_on_by_default_the_first_update_at_once(self) -> None:
        self.learning.look()
        self.assertEqual(len(self.started), 1)
        update = self.store.update(self.started[0])
        self.assertEqual(update["by"], "schedule")
        cutoff = datetime.fromisoformat(update["cutoff"])
        self.assertLess(abs((datetime.now(timezone.utc) - cutoff).total_seconds()), 60)

    def test_twelve_hours_after_the_last_one_ended(self) -> None:
        self._ended(11)
        self.learning.look()
        self.assertEqual(self.started, [], "11 hours: not yet")
        status = self.learning.status()
        self.assertEqual(status["every_hours"], 12)
        next_at = datetime.fromisoformat(status["next"])
        self.assertLess(abs((next_at - datetime.now(timezone.utc)).total_seconds() - 3600), 60,
                        "in an hour: 12 after the last ended")
        self._ended(12.1)
        self.learning.look()
        self.assertEqual(self.started, [], "the last to end counts, not an older one")
        self.store.db.execute("DELETE FROM learn_updates")
        self._ended(12.1)
        self.learning.look()
        self.assertEqual(len(self.started), 1, "12 hours: one started")

    def test_a_failed_one_counts_never_tried_again_every_minute(self) -> None:
        self._ended(1, state="failed")
        self.learning.look()
        self.assertEqual(self.started, [])

    def test_not_while_one_is_open(self) -> None:
        self._ended(20)
        paused = self.store.save_update({"cutoff": datetime.now(timezone.utc).isoformat(),
                                         "by": "you", "state": "paused", "plan": {}})
        self.learning.look()
        self.assertEqual(self.started, [], "a paused one waits for Continue: none beside it")
        status = self.learning.status()
        self.assertEqual((status["next"], status["after_this"]), ("", True))
        self.assertEqual(status["update"]["id"], paused)

    def test_update_now_pause_and_continue(self) -> None:
        self.learning.update_now()
        with self.assertRaises(ValueError):
            self.learning.update_now()
        update = self.store.open_update()
        self.assertEqual(update["by"], "you")
        self.learning.pause()
        self.assertEqual(self.store.open_update()["state"], "paused")
        self.learning.resume()
        self.assertEqual(self.store.open_update()["state"], "running")

    def test_always_on_and_the_limits_as_they_were(self) -> None:
        """No learning panel (the user, 2026-11-23): always on; its limits as before ("还是用之前的上限就行") - an
        older settings file's day's limits hold, unset none."""
        self.assertFalse(hasattr(self.learning, "set_auto"))
        self.assertEqual(self.learning.daily_limits(), {"input": 0, "output": 0}, "unset: none")
        self.config.set("learning_auto_on", False)
        self.config.set("learning_daily_input_tokens", 1000)
        self.config.set("learning_daily_output_tokens", 10)
        self.assertEqual((self.learning.auto_on(), self.learning.daily_limits()),
                         (True, {"input": 1000, "output": 10}))


class TheWorksLessonsAtTheEndTests(_Base):
    """ONE LOOP (the user, 2026-11-22: the only learning kept is the work's): the lessons engine's
    round - the work's natures and the stages since - at the end of each update, every 12 hours,
    no longer with the state heartbeat's round. Once an update; a failure of it fails nothing."""

    def setUp(self) -> None:
        super().setUp()
        self.learning = Learning(self.db, _Config(), None, self.dir / "data")
        # Nothing of this computer read: no conversations, one unit already read.
        self.learning.places.sessions = lambda *args, **kwargs: []
        self.learning._plan = lambda *args, **kwargs: {
            "units": [{"id": "work:made-up", "size": 0, "done_recent": True}], "reasoned": True}
        self.calls = []

    def _update(self) -> str:
        return self.store.save_update({"cutoff": datetime.now(timezone.utc).isoformat(),
                                       "by": "you", "state": "running", "plan": {}})

    def test_learned_once_at_the_end_of_an_update(self) -> None:
        self.learning.after_update = lambda: self.calls.append("lessons") or {
            "work": {"decided": {"promoted": 1}}}
        ident = self._update()
        self.learning._go(ident)
        update = self.store.update(ident)
        self.assertEqual(update["state"], "done")
        self.assertEqual(self.calls, ["lessons"])
        self.assertTrue(update["plan"]["lessons_learned"])
        self.assertEqual(update["plan"]["lessons"]["work"]["decided"]["promoted"], 1)
        # The same update carried on again (after a pause, a restart): not learned twice.
        update["state"] = "running"
        self.store.save_update(update)
        self.learning._go(ident)
        self.assertEqual(self.calls, ["lessons"])

    def test_a_failure_of_the_lessons_never_fails_the_update(self) -> None:
        def failing():
            raise RuntimeError("the made-up model is away")
        self.learning.after_update = failing
        ident = self._update()
        self.learning._go(ident)
        update = self.store.update(ident)
        self.assertEqual(update["state"], "done")
        self.assertIn("the made-up model is away", update["plan"]["lessons"]["failed"])

    def test_none_set_none_learned(self) -> None:
        ident = self._update()
        self.learning._go(ident)
        update = self.store.update(ident)
        self.assertEqual(update["state"], "done")
        self.assertNotIn("lessons_learned", update["plan"])


class WhatTheReviewerIsGivenTests(_Base):

    def _reason(self, statement, source, supports, **more):
        row = {"statement": statement, "source": source, "aspect": "output", "state": "active",
               "condition": {"dims": {"deliverable": ["deliverable:visual material"]},
                             "text": "visual material"},
               "objects": ["object:amount of text"], "predictions": [], "history": [],
               "support": float(len(supports))}
        row.update(more)
        rid = self.store.save_reason(row)
        for jid in supports:
            self.store.link(rid, jid, "supports")
        return rid

    def test_stated_first_inferred_on_two_observations_outside_never(self) -> None:
        slides = self.case("Defence slides", deliverable=["deliverable:slides"])
        poster = self.case("Conference poster", deliverable=["deliverable:poster"])
        one, two, three = self.judgment(slides), self.judgment(poster), self.judgment(slides)
        stated = self._reason("Listen, not read.", "stated", [one])
        inferred = self._reason("Reviewers have little time.", "inferred", [two, three])
        thin = self._reason("Thin evidence.", "inferred", [one])
        email = self._reason("Short emails.", "stated", [one],
                             condition={"dims": {"deliverable": ["deliverable:email"]}})
        found = Finder(self.db).answer("slides for a grant defence",
                                       {"deliverable": ["deliverable:slides"]},
                                       [{"q": "How much text a slide?", "kind": "output"}])
        given = found["found"]["reasons"]
        self.assertEqual(given[0], stated)
        self.assertIn(inferred, given)
        self.assertNotIn(thin, given)
        self.assertNotIn(email, given)
        self.assertIn("said by the user", found["text"])
        self.assertIn("inferred, confidence", found["text"])
        self.assertEqual(found["found"]["cases"][0], slides)

    def test_a_reason_the_model_says_does_not_hold_is_left_out(self) -> None:
        slides = self.case("Defence slides", deliverable=["deliverable:slides"])
        rid = self._reason("Listen, not read.", "stated", [self.judgment(slides)])
        said = Finder(self.db).answer("slides", {"deliverable": ["deliverable:slides"]}, [],
                                      ask=lambda system, content, most: {
                                          rid: {"holds": "no", "why": "a handout"}})
        self.assertEqual(said["found"]["reasons"], [])

    def test_each_question_its_few_reasons_and_the_unasked_expected(self) -> None:
        from personalized_agent.learning import find as find_module
        slides = self.case("Defence slides", deliverable=["deliverable:slides"])
        rids = [self._reason(f"Reason {n}.", "stated", [self.judgment(slides)]) for n in range(7)]
        questions = [{"q": "How much text a slide?", "kind": "output"},
                     {"q": "Which tool are the slides made in?", "kind": "fact"}]
        verdicts = {rid: {"holds": "yes", "answers": {"1": 3 - n % 2}} for n, rid in enumerate(rids[:5])}
        verdicts[rids[5]] = {"holds": "yes", "answers": {}, "expected": True}
        verdicts[rids[6]] = {"holds": "yes", "answers": {}}
        seen = []
        said = Finder(self.db).answer(
            "slides", {"deliverable": ["deliverable:slides"]}, questions,
            ask=lambda system, content, most: seen.append(content) or {"reasons": verdicts})
        self.assertIn("THE REVIEWER'S QUESTIONS:", seen[0])
        self.assertEqual(len(said["found"]["by_question"]["1"]), find_module.PER_QUESTION)
        self.assertEqual(said["found"]["by_question"]["1"][0], rids[0], "the best answer first")
        self.assertEqual(said["found"]["expected"], [rids[5]])
        self.assertNotIn(rids[6], said["found"]["reasons"], "answering nothing, expected by no one")
        self.assertIn("== QUESTION 2 (fact)", said["text"])
        self.assertIn("No reason learned answers this", said["text"])
        self.assertIn("FOR THE FACTS OF THIS PROJECT", said["text"])
        self.assertLessEqual(said["text"].count("    e.g. "), len(said["found"]["reasons"]),
                             "one example a reason")

    def test_long_cases_their_judgments_picked_for_the_questions(self) -> None:
        from personalized_agent.learning import find as find_module
        slides = self.case("Defence slides", deliverable=["deliverable:slides"])
        jids = [self.judgment(slides, direction=f"a long change, {n} " + "x" * 600) for n in range(80)]
        rid = self._reason("Listen, not read.", "stated", jids[:1])
        seen = []
        said = Finder(self.db).answer(
            "slides", {"deliverable": ["deliverable:slides"]}, [{"q": "How much text?", "kind": "output"}],
            ask=lambda system, content, most: seen.append(content) or {
                "reasons": {rid: {"holds": "yes", "answers": {"1": 3}}},
                "cases": {slides: [jids[7], jids[3], "J-not-of-it"]}})
        self.assertNotIn("CASES' JUDGMENTS", seen[0])
        self.assertIn("CASES' JUDGMENTS", seen[1], "picked in a second call")
        self.assertEqual(said["found"]["judgments_picked"], {slides: [jids[7], jids[3]]})
        self.assertLess(said["text"].index(jids[7]), said["text"].index(jids[3]), "most first")
        self.assertNotIn(jids[20], said["text"])
        self.assertIn(f"(78 more of the user's judgments in it: open_case {slides})", said["text"])
        self.assertLessEqual(len(said["text"]), find_module.PACKAGE_CHARS)

    def test_reasons_that_do_not_fit_are_left_out_whole_the_cases_stay(self) -> None:
        from personalized_agent.learning import find as find_module
        slides = self.case("Defence slides", deliverable=["deliverable:slides"])
        jid = self.judgment(slides)
        rids = [self._reason(f"Reason {n}: " + "y" * 3000, "stated", [jid]) for n in range(30)]
        questions = [{"q": f"Question {n}?", "kind": "output"} for n in range(12)]
        said = Finder(self.db).answer(
            "slides", {"deliverable": ["deliverable:slides"]}, questions,
            ask=lambda system, content, most: {"reasons": {
                rid: {"holds": "yes", "answers": {str(1 + n % 12): 3}} for n, rid in enumerate(rids)}})
        self.assertNotIn("(cut:", said["text"])
        self.assertLessEqual(len(said["text"]), find_module.PACKAGE_CHARS)
        self.assertIn(f"CASE {slides}", said["text"])
        self.assertLess(len(said["found"]["reasons"]), 30)

    def test_a_case_in_full_once_and_its_reason_page_by_page(self) -> None:
        slides = self.case("Defence slides", deliverable=["deliverable:slides"])
        jids = [self.judgment(slides) for _ in range(20)]
        rid = self._reason("Listen, not read.", "stated", jids)
        finder = Finder(self.db)
        self.assertIn("the user's judgments in it", finder.open_case(slides))
        first, second = finder.open_reason(rid, 1), finder.open_reason(rid, 2)
        self.assertIn("(more: page 2)", first)
        self.assertNotIn("(more:", second)


class LearningAgainTests(_Base):
    """Once: what was learned is backed up whole and emptied - the places
    listed and left out stay - and the next update learns from nothing."""

    def test_backed_up_emptied_and_only_once(self) -> None:
        from personalized_agent.learning.fresh import AGAIN, learn_again
        case = self.case("Grant defence slides", deliverable=["deliverable:slides"])
        self.judgment(case)
        self.store.save_unit({"id": "place:1", "kind": "place", "key": str(self.dir / "grant"),
                              "title": "Coastal grant", "folders": [], "marks": {}})
        self.store.save_update({"cutoff": "2026-05-01T00:00:00+00:00", "by": "you",
                                "state": "paused", "plan": {"units": []}})
        copies = self.dir / "learning" / "copies"
        copies.mkdir(parents=True)
        (copies / "a.txt").write_text("a copy of a document", encoding="utf-8")
        config = _Config(learning_places=[{"path": "D:/grant", "kind": "folder"}])

        said = learn_again(self.db, config, self.dir)
        backup = Path(said["backup"])
        self.assertTrue((backup / "agent.db").is_file())
        self.assertTrue((backup / "copies" / "a.txt").is_file(), "the copies go with it")
        self.assertFalse(copies.exists())
        for table in ("learn_cases", "learn_judgments", "learn_units", "learn_updates"):
            self.assertEqual(self.db.query_one(f"SELECT COUNT(*) AS n FROM {table}")["n"], 0, table)
        import sqlite3
        kept = sqlite3.connect(str(backup / "agent.db"))
        self.assertEqual(kept.execute("SELECT COUNT(*) FROM learn_cases").fetchone()[0], 1)
        kept.close()
        # The fixed words are there again; the places stay.
        self.assertTrue(Vocabulary(self.db).fixed_listing(("deliverable",)))
        self.assertTrue(self.db.query_one("SELECT COUNT(*) AS n FROM learn_terms")["n"])
        self.assertEqual(config.get("learning_places"), [{"path": "D:/grant", "kind": "folder"}])
        self.assertTrue(config.get(AGAIN))
        # Once only.
        self.store.save_update({"cutoff": "2026-05-02T00:00:00+00:00", "by": "you",
                                "state": "done", "plan": {}})
        self.assertEqual(learn_again(self.db, config, self.dir), {})
        self.assertEqual(self.db.query_one("SELECT COUNT(*) AS n FROM learn_updates")["n"], 1)

    def test_nothing_learned_nothing_backed_up(self) -> None:
        from personalized_agent.learning.fresh import AGAIN, learn_again
        config = _Config()
        self.assertEqual(learn_again(self.db, config, self.dir), {})
        self.assertFalse((self.dir / "backups").exists())
        self.assertTrue(config.get(AGAIN))


class TheWalkRulesTests(unittest.TestCase):
    """What a walk of the user's folders leaves alone (common/walk_rules.py - the local
    index's rules once, kept for the learning's walk when it was taken out, 2026-11-22)."""

    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="pa-walk-rules-"))

    def tearDown(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)

    def test_folders_never_gone_into(self) -> None:
        from personalized_agent.common import walk_rules as rules
        for name in (".git", "node_modules", "__pycache__", ".venv", ".ssh", "build"):
            self.assertTrue(rules.skipped_folder(self.folder / name), name)
        venv = self.folder / "myenv"
        venv.mkdir()
        (venv / "pyvenv.cfg").write_text("home = x")
        self.assertTrue(rules.skipped_folder(venv))
        # A folder of the user's called "library" is theirs.
        self.assertFalse(rules.skipped_folder(self.folder / "library"))
        self.assertFalse(rules.skipped_folder(self.folder / "notes"))
        # The places it may never go.
        self.assertTrue(rules.skipped_folder(self.folder / "data" / "sub",
                                             never=[self.folder / "data"]))

    def test_secrets_and_files_only_in_the_cloud(self) -> None:
        from personalized_agent.common import walk_rules as rules
        self.assertTrue(rules.secret_name("api_key.txt"))
        self.assertTrue(rules.secret_name(".env"))
        self.assertFalse(rules.secret_name("notes.md"))

        class Info:
            st_file_attributes = 0x00400000
        self.assertTrue(rules.cloud_only(Info(), "report.docx"))
        self.assertTrue(rules.cloud_only(type("I", (), {})(), ".report.docx.icloud"))
        self.assertFalse(rules.cloud_only(type("I", (), {"st_file_attributes": 0})(),
                                          "report.docx"))


if __name__ == "__main__":
    unittest.main()
