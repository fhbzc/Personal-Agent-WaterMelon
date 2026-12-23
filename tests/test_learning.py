"""LEARNING (personalized_agent/learning/): the shared words, what is never
sent or kept, the agents' records, the places, whether a reason's condition
covers a job, the update's clock, and what a reviewer is given. (Reading a unit, the reasons and the never
list's own tests went with the old learning, 2026-12-15: "删掉可以的".) No model
is called: each model answer is made up here, and so is everything read -
fictional projects (a grant on coastal erosion, a restored motorcycle)."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from personalized_agent.data_manage.storage.database import Database
from personalized_agent.learning import records
from personalized_agent.learning.find import Finder
from personalized_agent.learning.match import coverage, fits_its_cases
from personalized_agent.learning.places import Places
from personalized_agent.learning.scrub import scrub
from personalized_agent.learning.service import Learning
from personalized_agent.learning.store import LearningStore
from personalized_agent.learning.vocab import Vocabulary

#: These tests make their made-up projects in the system's folder for passing
#: files, which learning never reads: here it is a folder of its own instead.
_PASSING = Path(tempfile.gettempdir()) / "made-up-passing-files"
_temp_roots = mock.patch.object(records, "_temp_roots", lambda: [str(_PASSING)])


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
        self.assertTrue(schema.SCHEMA_BY_KEY["learning_auto_on"].default)
        self.assertNotIn("learning_times", schema.SCHEMA_BY_KEY)
        self.assertEqual(schema.SCHEMA_BY_KEY["learning_reads_per_update"].default, 100)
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
