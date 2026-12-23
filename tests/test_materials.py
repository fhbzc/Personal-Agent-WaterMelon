"""A state's materials: linked and kept when the state is written, the
pictures no state wanted dropped at the end of the run, a stage's references
taken from them - and the copies cleared once nothing can cite them.

(The tests of the stage writer shown a state's materials and attaching them, and of a deliverable typed and its
commit looked up as it was written, went with that writer, 2026-12-15: "你检查一下能不能删", after "我现在没有work
页面了，删掉". And those of the past states given materials once, an agent session found whole, paths as people
write them made whole and past stages pinned down once, went with what did that, 2026-12-15: "删掉吧，work 运行也别
读这个了".)"""

from __future__ import annotations

import os
import time
import unittest
import unittest.mock
import zipfile
from datetime import timedelta
from pathlib import Path

from support import TemporaryAgent

from personalized_agent.agent.states.store import State
from personalized_agent.common.events.models import ListenerEvent, utcnow
from personalized_agent.heartbeat.experience import materials as materials_module
from personalized_agent.heartbeat.experience.materials import Materials
from personalized_agent.heartbeat.experience.references import collect_garbage
from personalized_agent.heartbeat.experience.store import ExperienceStore


def _docx(path: Path, words: str) -> Path:
    with zipfile.ZipFile(path, "w") as box:
        box.writestr("word/document.xml",
                     f'<w:document><w:body><w:p><w:r><w:t>{words}</w:t></w:r>'
                     f'</w:p></w:body></w:document>')
    return path


class _Base(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        self.root = Path(self.app.library.root) / "references"
        self.materials = Materials(self.app.db, self.root)
        self.now = utcnow()
        self.window = {"from": (self.now - timedelta(minutes=15)).isoformat(),
                       "to": self.now.isoformat()}
        self.home = Path(self.app.library.root).parent

    def tearDown(self) -> None:
        self.agent.cleanup()

    def _event(self, kind, minutes_ago, **data):
        event = ListenerEvent(event_type=kind, source="test",
                              timestamp=self.now - timedelta(minutes=minutes_ago),
                              data=data)
        self.app.raw_store.add_event(event)
        return event

    def _state(self, title="They revise the FieldNotes slides.", detail="",
               evidence=()):
        return self.app.states.add(State(
            title=title, detail=detail or title,
            starts_at=self.now - timedelta(minutes=14), ends_at=self.now,
            metadata={"evidence": list(evidence), "looked_at": self.window}))


class WhatIsLinkedTests(_Base):

    def test_the_three_sources_of_links(self) -> None:
        chosen = self._event("browser.navigation", 10, url="https://arxiv.org/abs/1",
                             title="A paper")
        cited = self._event("screen.text", 9, window_title="Notes — Editor",
                            text="the plan for section 3")
        mine = self._event("assistant.message", 8, role="user",
                           session_id="7d1e5b20-aaaa", project=r"C:\work\fieldnotes",
                           text="make the slides denser")
        harness = self._event("assistant.message", 7, role="user",
                              session_id="7d1e5b20-aaaa",
                              text="Another Claude session sent a message: x")
        elsewhere = self._event("assistant.message", 6, role="user",
                                session_id="ffffffff-bbbb", project=r"C:\other",
                                text="unrelated")
        state = self._state(detail="In Claude Code session 7d1e5b20.",
                            evidence=[f"the notes ({cited.id})"])
        made = {m["event_id"]: m for m in
                self.materials.link(state, [chosen.id], self.window)}
        self.assertEqual(set(made), {chosen.id, cited.id, mine.id})
        how = {row["event_id"]: row["linked_by"] for row in self.app.db.query(
            "SELECT event_id, linked_by FROM state_materials")}
        self.assertEqual(how, {chosen.id: "model", cited.id: "evidence",
                               mine.id: "session"})
        self.assertNotIn(harness.id, made)
        self.assertNotIn(elsewhere.id, made)
        words = Path(made[mine.id]["copies"]["text"]).read_text(encoding="utf-8")
        self.assertIn("make the slides denser", words)


class WhatIsKeptTests(_Base):

    def test_a_document_keeps_its_text_and_the_file(self) -> None:
        original = _docx(self.home / "FieldNotes draft.docx", "Notes on caching")
        opened = self._event("filesystem.opened", 5, path=str(original))
        [made] = self.materials.link(self._state(), [opened.id], self.window)
        copies = made["copies"]
        self.assertEqual(Path(copies["raw"]).read_bytes(), original.read_bytes())
        self.assertIn("Notes on caching",
                      Path(copies["text"]).read_text(encoding="utf-8"))
        self.assertTrue(str(copies["raw"]).startswith(str(self.root)))
        # The original is named, never moved.
        self.assertEqual(made["location"], str(original))
        self.assertTrue(original.exists())

    def test_a_pdf_keeps_both(self) -> None:
        pdf = self.home / "paper.pdf"
        pdf.write_bytes(b"%PDF-1.4 not really")
        opened = self._event("filesystem.opened", 5, path=str(pdf))
        with unittest.mock.patch.object(materials_module, "extract_text",
                                        return_value="the abstract"):
            [made] = self.materials.link(self._state(), [opened.id], self.window)
        self.assertEqual(sorted(made["copies"]), ["raw", "text"])

    def test_a_text_file_is_its_own_text_and_a_big_file_no_copy(self) -> None:
        notes = self.home / "notes.md"
        notes.write_text("# plan", encoding="utf-8")
        big = self.home / "big.pdf"
        big.write_bytes(b"x" * 2048)
        one = self._event("filesystem.modified", 5, path=str(notes))
        two = self._event("filesystem.opened", 4, path=str(big))
        with unittest.mock.patch.object(materials_module, "COPY_AT_MOST", 1024):
            made = {m["event_id"]: m for m in
                    self.materials.link(self._state(), [one.id, two.id], self.window)}
        # A text file: its raw copy is its text - one file, both names.
        copies = made[one.id]["copies"]
        self.assertEqual(sorted(copies), ["raw", "text"])
        self.assertEqual(copies["raw"], copies["text"])
        self.assertNotIn("raw", made[two.id]["copies"])
        self.assertEqual(made[two.id]["location"], str(big))

    def test_a_window_read_in_pieces_is_kept_whole(self) -> None:
        title = "Invitation to work on FieldNotes - Gmail — Mozilla Firefox"
        self._event("screen.text", 9, window_title=title, text="Dear Robin,\nJoin us?")
        last = self._event("screen.text", 8, window_title=title, text="Join us?\nBest, Sam")
        [made] = self.materials.link(self._state(), [last.id], self.window)
        body = Path(made["copies"]["text"]).read_text(encoding="utf-8").split("---", 1)[1]
        self.assertEqual([l for l in body.splitlines() if l],
                         ["Dear Robin,", "Join us?", "Best, Sam"])


class ACopyOutlivesTheRawRowTests(_Base):

    def test_linked_again_after_the_raw_row_is_let_go(self) -> None:
        """The copy is looked for before the raw row, because the copy is
        what is kept: an event a later state cites again, after the raw
        activity has been let go by age, still links to its copy."""
        cited = self._event("browser.navigation", 10, url="https://arxiv.org/abs/1",
                            title="A paper")
        [first] = self.materials.link(self._state(), [cited.id], self.window)
        self.app.db.execute("DELETE FROM raw_events WHERE id = ?", (cited.id,))
        later = self._state(title="They cite the paper again.")
        [again] = self.materials.link(later, [cited.id], self.window)
        self.assertEqual(again["location"], first["location"])
        self.assertIn(later.id, self.materials.of_states([later.id]))

    def test_never_kept_and_gone_is_not_linked(self) -> None:
        self.assertEqual(self.materials.link(self._state(), ["event_0123456789ab"],
                                             self.window), [])


class ThePicturesNoStateWantedTests(_Base):

    def _picture(self, minutes_ago, name):
        path = self.root / "screens" / "today" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"jpg")
        return self._event("screen.shot", minutes_ago, path=str(path),
                           window_title=name), path

    def test_dropped_at_the_end_of_the_run_that_read_them(self) -> None:
        wanted, kept = self._picture(10, "slide.jpg")
        _unwanted, dropped = self._picture(9, "video.jpg")
        _later, untouched = self._picture(-5, "after-the-window.jpg")
        self.materials.link(self._state(), [wanted.id], self.window)
        said = self.materials.drop_unlinked_pictures(self.window)
        self.assertEqual((said["kept"], said["deleted"]), (1, 1))
        self.assertTrue(kept.exists())
        self.assertFalse(dropped.exists())
        self.assertTrue(untouched.exists(), "taken after the stretch: the next run's")


class TheWorkIsModelledOnTheUsersOwnTests(unittest.TestCase):

    # (The reviewer judging by what was learned of the user's own work, and the builder told it may open every
    # reference, went with the thorough way, 2026-12-16: "thorough 可以都删掉".)

    def test_where_things_are_and_no_search_of_an_index(self) -> None:
        """The local index removed (the user, 2026-11-22: "remove it"): no search_files tool;
        the work agent is told where things are - the project's own folders, the user's work
        folders, search_context, and the Claude Code and Codex conversation records, searched
        directly."""
        from unittest import mock
        from personalized_agent.agent.work import parallel, runner
        from personalized_agent.agent.work.tools import WorkTools
        said = runner.WHERE_THINGS_ARE
        for words in ("~/.claude/projects", "~/.codex/sessions", "find_in_files", "find_files",
                      "search_context", "folders its tasks were done in"):
            self.assertIn(words, said)
        for name in ("ALONE_SYSTEM",):
            self.assertIn("{where_things_are}", getattr(runner, name), name)
        for text in (runner.ALONE_SYSTEM, runner.QUICK_RULES,
                     runner.MONITOR_SYSTEM, said):
            self.assertNotIn("search_files", text)
        self.assertIn("~/.claude/projects", runner.MONITOR_SYSTEM)
        self.assertNotIn("search_files", runner.MONITOR_TOOLS)
        self.assertNotIn("search_files", parallel.READ_ONLY)
        self.assertFalse(hasattr(WorkTools, "search_files"))
        tools = WorkTools.__new__(WorkTools)
        tools.runtime = mock.Mock()
        tools.runtime.policy.write_roots = ["."]
        self.assertNotIn("search_files", {one.name for one in tools._all_specs()})
        self.assertIn("find_in_files", {one.name for one in tools._all_specs()})


class TheBackstopTests(_Base):

    def _age(self, path: Path, days: float) -> None:
        when = time.time() - days * 86400
        os.utime(path, (when, when))

    def test_from_the_cutoff_and_never_the_users_files(self) -> None:
        old = self._event("screen.text", 5, window_title="Old notes", text="old")
        new = self._event("screen.text", 4, window_title="New notes", text="new")
        cited_e = self._event("screen.text", 3, window_title="Cited notes", text="c")
        old_state, new_state, cited_state = self._state(), self._state(), self._state()
        [old_m] = self.materials.link(old_state, [old.id], self.window)
        [new_m] = self.materials.link(new_state, [new.id], self.window)
        [cited_m] = self.materials.link(cited_state, [cited_e.id], self.window)
        cutoff = self.now
        long_ago = (cutoff - timedelta(days=60)).isoformat()
        for state in (old_state, cited_state):
            self.app.db.execute("UPDATE states SET created_at = ? WHERE id = ?",
                                (long_ago, state.id))
        for made in (old_m, new_m, cited_m):
            self._age(Path(made["copies"]["text"]), 60)
        ExperienceStore(self.app.db).add_stage({
            "task_id": "t", "kind": "execution", "summary": "s",
            "work": {"references": [{"material": cited_e.id,
                                     "copies": cited_m["copies"]}]}})
        users = self.home / "mine.txt"
        users.write_text("mine", encoding="utf-8")
        self._age(users, 900)
        said = collect_garbage(self.app.db, self.root, 30, cutoff.isoformat())
        self.assertFalse(Path(old_m["copies"]["text"]).exists())
        self.assertTrue(Path(new_m["copies"]["text"]).exists(),
                        "a state within 30 days of the cutoff may still be cited")
        self.assertTrue(Path(cited_m["copies"]["text"]).exists())
        self.assertTrue(users.exists())
        self.assertEqual(said["links_dropped"], 1)
        self.assertEqual(self.materials.of_states([old_state.id]), {})


class WhatAStageNamesIsPinnedDownTests(unittest.TestCase):

    def test_a_path_cut_short_is_found_whole(self) -> None:
        import tempfile
        root = Path(tempfile.mkdtemp())
        deep = root / "Research" / "survey" / "a" / "b" / "replication" / "scripts"
        deep.mkdir(parents=True)
        (root / "Research" / "survey" / "other").mkdir()
        cut = str(root / "Research" / "survey") + r"\...\replication\scripts"
        self.assertEqual(Materials.whole_path(cut), str(deep))
        self.assertIsNone(Materials.whole_path(str(root) + r"\...\nothing"))
        self.assertIsNone(Materials.whole_path(str(deep)), "not cut short")
