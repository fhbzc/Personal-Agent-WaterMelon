"""THE WORK'S LEARNING AS AN EXAMPLE LIBRARY (learning/examples.py, item 9; the user, 2026-11-22, the redesign's
sections 5, 12, 17, 18): the candidates - documents in the task folders, the before/after pairs, what the user sent,
their words to coding agents - never a protected place; the author's tier by code; the tags in ONE small-model call a
batch, first lines only; at most N new ones an update; the index checked again (a move followed, a deletion dropped);
find_examples ranked by tags and tier; remove and pin; the lessons round off while the library is on; the work
sessions' worker and reviewer given the matched ones. Everything here is made up - a lighthouse restoration grant, a
beekeeping club, a harbour survey."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import support  # noqa: F401

from personalized_agent.data_manage.storage.database import Database
from personalized_agent.learning import example_sources as sources
from personalized_agent.learning import records
from personalized_agent.learning.examples import BATCH, ExampleLibrary, ROLE, TASK
from personalized_agent.models.base import ModelResponse

LONG = ("The lighthouse restoration grant reached its second milestone this quarter: the lantern room glazing was "
        "replaced, the spiral stair was surveyed and the volunteers logged two hundred hours. ") * 3
TAIL = "THE VERY LAST SENTENCE OF THE REPORT, never sent to the small model."


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)

    def set(self, key, value, internal=False):
        self[key] = value
        return value

    def lines(self, key):
        return list(super().get(key) or [])


class _Places:
    """The Work projects and the coding agents' conversations, made up."""

    def __init__(self, projects, sessions=None):
        self.projects, self._sessions = projects, sessions if sessions is not None else []

    def work_projects(self, db, folders=True):
        return self.projects

    def sessions(self):
        return list(self._sessions)

    def sessions_in(self, folder, sessions=None):
        return [one for one in (sessions if sessions is not None else self._sessions)
                if one.cwd and records.is_within(one.cwd, folder)]

    def excluded(self):
        return []


class _Small:
    """The small model, made up: it tags what it is given by the item's name - and keeps every request."""

    def __init__(self, skip=(), fail=False):
        self.skip, self.fail, self.asked = tuple(skip), fail, []

    def invoke(self, request, role=""):
        self.asked.append((request, role))
        if self.fail:
            return ModelResponse(text="not json at all")
        asked = json.loads(request.messages[0]["content"])
        if "fields" in asked:                 # THE GROUPING STEP: each new value a group of its own name
            return ModelResponse(text=json.dumps({"groups": {
                field: {value: value for value in one["new_values"]} for field, one in asked["fields"].items()}}))
        items = asked["items"]
        out = []
        for one in items:
            name = one["name"].lower()
            if any(word in name for word in self.skip):
                out.append({"n": one["n"], "skip": True})
                continue
            deck = name.endswith(".pptx") or "deck" in name
            message = one["kind"] == "message"
            out.append({"n": one["n"], "title": one["name"][:60], "work_type": "writing",
                        "content_type": "slides" if deck else ("chat message" if message else "report"),
                        "deliverable_type": "slide deck" if deck else ("message" if message else "document"),
                        "audience": "funder" if ("grant" in name or "funder" in name) else "club members",
                        "purpose": "report progress"})
        return ModelResponse(text=json.dumps({"items": out}))


def _docx(path: Path, text: str, creator: str = "Ada Lovelace", last: str = "Ada Lovelace") -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", f"<w:document><w:t>{text}</w:t></w:document>")
        archive.writestr("docProps/core.xml", f"<cp:coreProperties><dc:creator>{creator}</dc:creator>"
                                              f"<cp:lastModifiedBy>{last}</cp:lastModifiedBy></cp:coreProperties>")
    return path


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="examples-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.db = Database(self.root / "data" / "agent.db")
        self.addCleanup(self.db.close)
        self.project = self.root / "lighthouse"
        self.project.mkdir()
        (self.project / "README.md").write_text("# The lighthouse\n", encoding="utf-8")
        self.config = _Config()
        self.sessions = []
        self.places = _Places([{"id": "proj_light", "title": "Lighthouse restoration", "folders": [str(self.project)]}],
                              self.sessions)
        self.model = _Small()
        self.handed = set()
        self.library = self._library()

    def _library(self, **more) -> ExampleLibrary:
        return ExampleLibrary(self.db, self.config, self.model, self.root / "data" / "learning" / "examples",
                              places=self.places, never=[self.root / "data"], pairs_root=self.root / "data" / "projects",
                              handed=lambda: self.handed, **more)

    def write(self, name: str, text: str = LONG, folder: Path = None) -> Path:
        path = (folder or self.project) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def session(self, wrote: Path = None, text: str = "", turns=()):
        one = records.Session(path=str(self.root / f"session{len(self.sessions)}.jsonl"), tool="claude",
                              id=f"s{len(self.sessions)}", cwd=str(self.project), started="2026-11-20T09:00:00Z",
                              ended="2026-11-20T10:00:00Z")
        if wrote is not None:
            one.edits.append(records.Edit("2026-11-20T09:30:00Z", str(wrote), text))
        for at, said in turns:
            one.turns.append(records.Turn(at, "user", said))
        self.sessions.append(one)
        return one

    def names(self):
        return sorted(Path(one["where"]).name if one["kind"] in ("document", "pointed") else one["kind"]
                      for one in self.library.entries())


class TheCandidatesTests(_Base):

    def test_documents_in_the_task_folders_and_what_the_user_sent(self) -> None:
        self.write("grant_progress_report.md")
        from personalized_agent.heartbeat.connections.store import ConnectionsStore
        from personalized_agent.society.service import SCHEMA
        ConnectionsStore(self.db)
        now = datetime.now(timezone.utc).isoformat()
        self.db.execute("INSERT INTO connection_people (id, name, created_at, updated_at) VALUES ('p1', "
                        "'Grace Harbour', ?, ?)", (now, now))
        self.db.execute("INSERT INTO connection_writing (id, person_id, at, channel, text, source, created_at) VALUES "
                        "('w1', 'p1', ?, 'Email', ?, 'screen', ?)",
                        (now, "Dear Grace, thank you for the survey notes; could we move the boat trip to Thursday "
                              "morning?", now))
        self.db.execute("INSERT INTO listener_wechat_conversations (id, account_id, peer_name, header_key, kind, "
                        "created_at, last_seen_at) VALUES ('c1', 'me', 'Beekeeping club', 'h1', 'group', ?, ?)",
                        (now, now))
        self.db.execute("INSERT INTO listener_wechat_messages (id, conversation_id, sender_role, text, content_status, "
                        "first_seen_at, last_seen_at, payload) VALUES ('m1', 'c1', 'self', ?, 'ok', ?, ?, '{}')",
                        ("Dear all, the spring inspection is on Saturday at ten; bring your veils and the new frames.",
                         now, now))
        self.db.execute("INSERT INTO listener_wechat_messages (id, conversation_id, sender_role, text, content_status, "
                        "first_seen_at, last_seen_at, payload) VALUES ('m2', 'c1', 'self', 'ok', 'ok', ?, ?, '{}')",
                        (now, now))
        self.db.execute("INSERT INTO listener_wechat_messages (id, conversation_id, sender_role, text, content_status, "
                        "first_seen_at, last_seen_at, payload) VALUES ('m3', 'c1', 'other', ?, 'ok', ?, ?, '{}')",
                        ("Someone else's long message about the hives and the frames and the honey harvest.", now, now))
        self.db.connection.executescript(SCHEMA)
        for ident, written, sent in (("sm1", "user", "user"), ("sm2", "agent", "user"), ("sm3", "agent", "agent")):
            self.db.execute("INSERT INTO society_messages (id, direction, status, peer_id, peer_name, text, written_by, "
                            "sent_by, created_at, updated_at, sent_at) VALUES (?, 'out', 'sent', 'pa-HARB-0001', "
                            "'Harbour office', ?, ?, ?, ?, ?, ?)",
                            (ident, f"About the harbour survey ({ident}): the tide tables for next week are attached, "
                                    "and the survey boat leaves at seven.", written, sent, now, now, now))
        said = self.library.update()
        self.assertEqual(said["added"], 5, said)
        kept = {one["key"].split(":")[0]: one for one in self.library.entries()}
        self.assertIn("file", kept)
        tiers = {one["ident"]: one["tier"] for one in self.library.entries() if one["kind"] == "message"}
        self.assertEqual(tiers, {"m1": "user", "w1": "user", "sm1": "user", "sm2": "approved"},
                         "the user's own; the agent's draft they sent approved; the agent's own never; short ones not")
        # A message is kept where it is - opened from its store, never copied into the index.
        wechat = next(one for one in self.library.entries() if one["ident"] == "m1")
        self.assertNotIn("veils", json.dumps(wechat))
        self.assertIn("veils", self.library.open(wechat["id"])["text"])

    def test_never_a_protected_place(self) -> None:
        private = self.project / "diary"
        self.write("my_diary_notes.md", folder=private)
        self.config["listener_privacy_paths"] = [str(private)]
        own = self.root / "data" / "projects"
        self.write("the_agents_own_report.md", folder=own)
        self.places.projects[0]["folders"].append(str(own))
        self.write("grant_progress_report.md")
        self.library.update()
        self.assertEqual(self.names(), ["grant_progress_report.md"], "no privacy folder, never the agent's own")

    def test_a_before_after_pair_and_a_turn_to_a_coding_agent(self) -> None:
        pair = self.root / "data" / "projects" / "proj_light" / "examples" / "2026-11-22 101010 newsletter"
        pair.mkdir(parents=True)
        (pair / "before.md").write_text("The agent's draft of the newsletter.", encoding="utf-8")
        (pair / "after.md").write_text("The user's newsletter, shorter and warmer.", encoding="utf-8")
        (pair / "diff.txt").write_text("-draft\n+warmer", encoding="utf-8")
        (pair / "pair.json").write_text(json.dumps({"file": str(self.project / "newsletter.md"), "project": "proj_light",
                                                    "before": "before.md", "after": "after.md"}), encoding="utf-8")
        self.session(turns=[("2026-11-20T09:10:00Z", "Please draft the volunteer handbook for the lighthouse. Keep "
                                                     "it to two pages, warm but plain, and open with why the light "
                                                     "matters to the town. " * 4),
                            ("2026-11-20T09:20:00Z", "Traceback (most recent call last):\n  File \"x.py\"\n" * 30)])
        self.library.update()
        kinds = {one["kind"]: one for one in self.library.entries()}
        self.assertEqual(kinds["pair"]["tier"], "edited")
        self.assertEqual(kinds["conversation"]["tier"], "user")
        self.assertEqual(len([one for one in self.library.entries() if one["kind"] == "conversation"]), 1,
                         "a pasted log is no example")
        opened = self.library.open(kinds["pair"]["id"])
        self.assertIn("warmer", opened["after"])
        self.assertIn("BEFORE is the agent's draft", opened["said"])


class TheTiersByCodeTests(_Base):

    def test_user_edited_agent_and_approved(self) -> None:
        mine = self.write("grant_progress_report.md")
        theirs = self.write("agent_summary.md", "An agent's own summary of the lighthouse grant, every line of it. " * 8)
        self.session(theirs, theirs.read_text(encoding="utf-8"))
        both = self.write("volunteer_plan.md", "\n".join(f"Agent line {n} about the volunteer plan." for n in range(10)))
        self.session(both, both.read_text(encoding="utf-8"))
        both.write_text(both.read_text(encoding="utf-8") + "\n" + "\n".join(
            f"The user's own line {n} on who climbs the tower when." for n in range(8)), encoding="utf-8")
        copied = self.write("handed_budget.md", "The budget the agent handed over, copied as it was. " * 8)
        from personalized_agent.agent.work_stage.feedback import _sha
        self.handed.add(_sha(copied))
        self.library.update()
        tiers = {Path(one["where"]).name: one["tier"] for one in self.library.entries()}
        self.assertEqual(tiers, {"grant_progress_report.md": "user", "volunteer_plan.md": "edited",
                                 "handed_budget.md": "approved"}, "an agent's own is never one")
        self.assertTrue(mine.exists())

    def test_word_files_a_program_made(self) -> None:
        _docx(self.project / "lantern_report.docx", LONG)
        _docx(self.project / "made_by_script.docx", LONG, creator="python-docx", last="python-docx")
        _docx(self.project / "script_then_saved.docx", LONG, creator="python-docx", last="Ada Lovelace")
        self.library.update()
        tiers = {Path(one["where"]).name: one["tier"] for one in self.library.entries()}
        self.assertEqual(tiers, {"lantern_report.docx": "user", "script_then_saved.docx": "edited"})

    def test_an_agents_commit_under_the_files_old_name(self) -> None:
        # FOLLOWED THROUGH ITS RENAMES (the user, 2026-12-13): blame gives the lines to a commit made under the old
        # name - that commit an agent's, they are the agent's.
        import subprocess
        from personalized_agent.learning import authorship

        def git(*args: str) -> None:
            subprocess.run(["git", "-C", str(self.project), "-c", "user.name=Lighthouse Keeper",
                            "-c", "user.email=keeper@example.invalid", "-c", "commit.gpgsign=false", *args],
                           check=True, capture_output=True)
        git("init", "-q")
        text = "\n".join(f"Line {n} of the tide notes, as the agent wrote them." for n in range(12)) + "\n"
        (self.project / "tide_notes_draft.md").write_text(text, encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", "Tide notes\n\nCo-Authored-By: Claude <noreply@anthropic.com>")
        git("mv", "tide_notes_draft.md", "tide_notes.md")
        git("commit", "-q", "-m", "Renamed")
        path = self.project / "tide_notes.md"
        lines = text.splitlines()
        self.assertEqual(set(authorship.line_authors(path, lines, [])), {"agent"})


class TheTagsTests(_Base):

    def test_one_small_call_a_batch_with_first_lines_only(self) -> None:
        for n in range(BATCH + 3):
            self.write(f"report_{n:02d}_grant.md", LONG + "\n" + TAIL)
        said = self.library.update()
        self.assertEqual(said["calls"], 2, "23 new ones: two batches")
        self.assertEqual(said["added"], BATCH + 3)
        request, role = self.model.asked[0]
        self.assertEqual((request.task, role), (TASK, ROLE))
        sent = request.messages[0]["content"]
        self.assertIn("lighthouse restoration grant", sent)
        self.assertNotIn(TAIL, sent, "never the whole of anything")
        entry = self.library.entries()[0]
        self.assertEqual(entry["tags"]["audience"], ["funder"], "a field holds one value or several")
        self.assertFalse(any(key in entry for key in ("summary", "where_to_look")), "an index only")

    def test_a_name_that_says_nothing_gets_more_of_its_beginning(self) -> None:
        self.assertTrue(sources.name_says_nothing("untitled-3.md"))
        self.assertTrue(sources.name_says_nothing("新建文档.docx"))
        self.assertFalse(sources.name_says_nothing("lighthouse_grant_report.md"))
        self.write("draft2.md", "x " * 10 + LONG * 3)
        self.library.update()
        sent = json.loads(self.model.asked[0][0].messages[0]["content"])["items"][0]["first_lines"]
        self.assertGreater(len(sent), sources.FIRST_CHARS)

    def test_skipped_ones_are_not_asked_again_and_a_failed_call_keeps_nothing(self) -> None:
        self.write("settings_dump_grant.md")
        self.model.skip = ("settings_dump",)
        self.library.update()
        self.assertEqual(self.library.entries(), [])
        self.library.update()
        self.assertEqual(len(self.model.asked), 1, "looked at once")
        self.write("grant_progress_report.md")
        self.model.fail = True
        said = self.library.update()
        self.assertIn("could not tag", said["failed"])
        self.assertEqual(self.library.entries(), [])
        self.model.fail = False
        self.library.update()
        self.assertEqual(self.names(), ["grant_progress_report.md"], "looked at again next time")


class TheCapTests(_Base):

    def test_at_most_n_an_update(self) -> None:
        self.config["learning_examples_per_update"] = 3
        for n in range(5):
            self.write(f"report_{n}_grant.md")
        first = self.library.update()
        self.assertEqual((first["added"], first["calls"]), (3, 1))
        self.assertGreaterEqual(first["left"], 2)
        second = self.library.update()
        self.assertEqual(second["added"], 2, "the rest next time")
        self.assertEqual(len(self.library.entries()), 5)


class TheRecheckTests(_Base):

    def test_a_move_is_followed_and_a_deletion_dropped(self) -> None:
        moving = self.write("grant_progress_report.md")
        going = self.write("old_grant_letter.md", LONG + " A letter.")
        self.library.update()
        ident = {Path(one["where"]).name: one["id"] for one in self.library.entries()}["grant_progress_report.md"]
        (self.project / "archive").mkdir()
        moved = self.project / "archive" / "grant_progress_report_final.md"
        os.replace(moving, moved)
        going.unlink()
        # Deleted, AND its copy cleaned up (the user, 2026-11-24: with a copy, a deletion drops nothing - below).
        gone = next(one for one in self.library.entries() if Path(one["where"]).name == "old_grant_letter.md")
        self.library.copy_path(gone).unlink()
        said = self.library.recheck()
        self.assertEqual((said["moved"], said["dropped"]), (1, 1))
        self.assertEqual(Path(self.library.entry(ident)["where"]), moved)
        self.assertEqual(len(self.library.entries()), 1)

    def test_a_message_gone_from_its_store_is_dropped(self) -> None:
        from personalized_agent.society.service import SCHEMA
        self.db.connection.executescript(SCHEMA)
        now = datetime.now(timezone.utc).isoformat()
        self.db.execute("INSERT INTO society_messages (id, direction, status, peer_id, text, written_by, sent_by, "
                        "created_at, updated_at, sent_at) VALUES ('sm1', 'out', 'sent', 'pa-HARB-0001', ?, 'user', "
                        "'user', ?, ?, ?)", ("The survey boat leaves at seven; the tide tables are attached for you.",
                                             now, now, now))
        self.library.update()
        self.assertEqual(len(self.library.entries()), 1)
        self.db.execute("DELETE FROM society_messages WHERE id = 'sm1'")
        self.assertEqual(self.library.recheck()["dropped"], 1)

    def test_a_place_kept_twice_is_kept_once(self) -> None:
        # ONCE A PLACE (the user, 2026-12-13): the one added first stays, the later is taken out.
        self.write("grant_progress_report.md")
        self.library.update()
        index = self.library._read()
        first = next(iter(index["entries"].values()))
        index["entries"]["ex_again"] = dict(first, id="ex_again", added_at="2099-01-01T00:00:00+00:00")
        self.library._write(index)
        self.assertEqual(len(self.library.entries()), 2)
        with self.assertLogs("personalized_agent.learning.examples", "WARNING"):
            said = self.library.recheck()
        self.assertEqual(said["dropped"], 1)
        self.assertEqual([one["id"] for one in self.library.entries()], [first["id"]])

    def test_a_place_kept_already_is_not_added_again(self) -> None:
        self.write("grant_progress_report.md")
        self.library.update()
        first = self.library.entries()[0]
        with self.assertLogs("personalized_agent.learning.examples", "WARNING"):
            self.library._add([dict(first, id="ex_again")])
        self.assertEqual([one["id"] for one in self.library.entries()], [first["id"]])

    def test_a_file_an_agent_has_taken_over_is_dropped(self) -> None:
        path = self.write("grant_progress_report.md")
        self.library.update()
        text = "An agent rewrote the whole report from its first line, all of it now its own. " * 8
        path.write_text(text, encoding="utf-8")
        self.session(path, text)
        self.assertEqual(self.library.recheck()["dropped"], 1)


class FindExamplesTests(_Base):

    def setUp(self) -> None:
        super().setUp()
        self.write("grant_progress_report.md")
        self.write("club_newsletter.md", "Spring news for the beekeeping club members: the apiary, the frames. " * 6)
        with zipfile.ZipFile(self.project / "funder_review_deck.pptx", "w") as deck:
            deck.writestr("ppt/slides/slide1.xml", "<a:t>" + LONG + "</a:t>")
        self.library.update()

    def test_ranked_by_tags_then_tier(self) -> None:
        found = self.library.find("slides for the funder's review", "the funder, formal, ten minutes")
        self.assertEqual(Path(found[0]["where"]).name, "funder_review_deck.pptx")
        self.assertLessEqual(len(found), 4)
        # A small file: opened from the library's own copy, its original address beside it (the user, 2026-11-24).
        self.assertEqual(found[0]["open_with"], "find_examples open")
        self.assertTrue(found[0]["copy"])
        self.assertEqual(found[0]["original"], found[0]["where"])
        self.assertIn("written by the user", found[0]["tier_words"])
        self.assertEqual(self.library.find("zzz qqq"), [])

    def test_a_pin_comes_first_and_a_removal_is_never_added_again(self) -> None:
        news = next(one for one in self.library.entries() if "newsletter" in one["where"])
        self.library.pin(news["id"])
        found = self.library.find("a report on progress for the funder")
        self.assertEqual(found[0]["id"], news["id"], "pinned, and it matches")
        self.library.remove(news["id"])
        self.library.update()
        self.assertFalse(any("newsletter" in one["where"] for one in self.library.entries()))
        self.assertEqual(self.library.view()["removed"], 1)

    def test_the_work_tool(self) -> None:
        from personalized_agent.agent.work.tools import WorkTools
        tools = WorkTools.__new__(WorkTools)
        tools.examples = self.library.finder("proj_light")
        said = WorkTools.find_examples(tools, {"what": "slides for the funder", "occasion": {"audience": "funder"}})
        self.assertEqual(Path(said["examples"][0]["where"]).name, "funder_review_deck.pptx")
        self.assertIn("never their content", said["said"])
        self.assertIn("error", WorkTools.find_examples(tools, {}))
        opened = WorkTools.find_examples(tools, {"open": said["examples"][0]["id"]})
        self.assertIn("library's own copy", opened["said"])
        self.assertIn("lighthouse restoration grant", opened["text"])
        self.assertTrue(opened["text"].startswith("<<<REFERENCE"), "as data")


class FromTheChatTests(_Base):

    def test_a_file_pointed_to_as_an_example_is_pinned(self) -> None:
        elsewhere = self.root / "elsewhere"
        path = self.write("how_i_write_reports.md", folder=elsewhere)
        turns = [{"role": "user", "content": f"Use this as an example for the funder's reports: {path}"},
                 {"role": "assistant", "content": f"Noted {path}"}]
        self.assertEqual(self.library.from_chat("conv1", turns), 1)
        self.assertEqual(self.library.from_chat("conv1", turns), 0, "once")
        self.library.update()
        kept = [one for one in self.library.entries() if one["kind"] == "pointed"]
        self.assertEqual(len(kept), 1)
        self.assertTrue(kept[0]["pinned"])


class TheLibrarysOwnCopiesTests(_Base):
    """THE LIBRARY'S OWN COPIES (the user, 2026-11-24: "比较小的（比如小于5MB)的文件，是可以直接在agent的directory留一个copy。
    对比较大的，要不直接留本机地址，要不直接留网页地址。如果下次找的时候发现找不到了就删掉这个example, 重新再找一个"; "本地copy有保存的也要
    存一个原始地址，万一本地copy被清理了可以去原始地址看看")."""

    def entry_of(self, name: str) -> dict:
        return next(one for one in self.library.entries() if Path(one["where"]).name == name)

    def test_a_small_file_copied_and_opened_from_the_copy(self) -> None:
        path = self.write("grant_progress_report.md")
        said = self.library.update()
        self.assertEqual(said["copied"], 1)
        one = self.entry_of("grant_progress_report.md")
        copy = self.library.copy_path(one)
        from personalized_agent.agent.work_stage.feedback import _sha
        self.assertEqual(copy, self.root / "data" / "learning" / "examples" / "copies" / f"{_sha(path)}.md",
                         "in the library's own folder, by its content's hash")
        self.assertEqual((Path(one["where"]), one["copy_sha"]), (path, one["sha"]), "its original address kept too")
        path.write_text("The user rewrote it into something else entirely, about the harbour. " * 6, encoding="utf-8")
        opened = self.library.open(one["id"])
        self.assertIn("lighthouse restoration grant", opened["text"], "read from the copy, as it was")
        self.assertEqual(opened["copy_path"], str(copy))
        self.assertEqual(opened["original"], str(path))

    def test_a_large_file_kept_by_its_path_only(self) -> None:
        from personalized_agent.learning.examples import EXAMPLE_COPY_MOST
        big = self.write("grant_full_dossier.md", LONG + "\n" + "x" * EXAMPLE_COPY_MOST)
        self.library.update()
        one = self.entry_of("grant_full_dossier.md")
        self.assertNotIn("copy", one)
        self.assertFalse((self.root / "data" / "learning" / "examples" / "copies").exists())
        self.assertEqual(self.library.shown(one)["open_with"], "read_file")
        self.assertIn(f"read_file: {big}", self.library.open(one["id"])["said"])

    def test_the_original_deleted_the_copy_is_the_example_now(self) -> None:
        path = self.write("grant_progress_report.md")
        self.library.update()
        one = self.entry_of("grant_progress_report.md")
        path.unlink()
        said = self.library.recheck()
        self.assertEqual((said["dropped"], said["kept_by_copy"]), (0, 1), "a copy present: nothing dropped")
        self.assertTrue(self.library.entry(one["id"])["original_gone_at"])
        self.assertEqual(Path(self.library.entry(one["id"])["where"]), path, "its original address kept")
        self.assertEqual([found["id"] for found in self.library.find("a progress report for the funder")], [one["id"]])
        self.assertIn("lighthouse restoration grant", self.library.open(one["id"])["text"])

    def test_the_copy_cleaned_up_served_from_the_original_and_made_again(self) -> None:
        self.write("grant_progress_report.md")
        self.library.update()
        one = self.entry_of("grant_progress_report.md")
        copy = self.library.copy_path(one)
        copy.unlink()
        opened = self.library.open(one["id"])
        self.assertIn("lighthouse restoration grant", opened["text"], "from its original address")
        self.assertTrue(copy.is_file(), "the copy made again from it")
        copy.unlink()
        self.assertEqual(self.library.recheck()["copied"], 1, "and at the update's re-check")
        self.assertTrue(copy.is_file())

    def test_both_gone_dropped_and_the_next_match_given(self) -> None:
        for name in ("grant_progress_report.md", "grant_quarter_report.md", "grant_year_report.md"):
            self.write(name, LONG + f" ({name})")
        self.library.update()
        before = self.library.find("a progress report for the funder", most=2)
        self.assertEqual(len(before), 2)
        first = self.library.entry(before[0]["id"])
        Path(first["where"]).unlink()
        self.library.copy_path(first).unlink()
        after = self.library.find("a progress report for the funder", most=2)
        self.assertEqual(len(after), 2, "another in its place")
        self.assertNotIn(first["id"], [one["id"] for one in after])
        self.assertIsNone(self.library.entry(first["id"]), "dropped")
        index = json.loads(self.library.path.read_text(encoding="utf-8"))
        self.assertIn(first["key"], index["gone"], "marked gone - not added again from there while it is gone")
        # Opened when it is gone: dropped, and others given instead.
        second = self.library.entry(after[0]["id"])
        Path(second["where"]).unlink()
        copy = self.library.copy_path(second)
        copy.unlink()
        said = self.library.open(second["id"])
        self.assertTrue(said["dropped"])
        self.assertEqual([one["id"] for one in said["instead"]], [after[1]["id"]])
        self.assertEqual(len(self.library.entries()), 1)
        self.library.update()
        self.assertEqual(len(self.library.entries()), 1, "the gone ones not added again")

    def test_never_copied_from_what_the_library_never_reads(self) -> None:
        from unittest import mock
        private = self.root / "private_notes"
        self.config["listener_privacy_paths"] = [str(private)]
        cases = {"a privacy folder": self.write("grant_private.md", folder=private),
                 "named like a secret": self.write("grant_password_list.md", folder=self.root / "elsewhere"),
                 "the agent's own folders": self.write("grant_report.md", folder=self.root / "data" / "projects"),
                 "the library's own": self.write("grant_copy.md", folder=self.library.folder / "copies")}
        for why, path in cases.items():
            self.assertTrue(self.library.not_copied(path, path.stat()), why)
            self.assertEqual(self.library._make_copy(path), {}, why)
        cloud = self.write("grant_cloud_report.md", folder=self.root / "elsewhere")
        with mock.patch("personalized_agent.common.walk_rules.cloud_only", lambda info, name: True):
            self.assertIn("cloud", self.library.not_copied(cloud, cloud.stat()))
            self.assertEqual(self.library._make_copy(cloud), {})
        self.assertEqual(self.library.not_copied(cloud, cloud.stat()), "", "an ordinary file of the user's may be")

    def test_copies_go_with_their_entries_and_orphans_are_cleaned(self) -> None:
        self.write("grant_progress_report.md")
        self.write("grant_progress_report_again.md")          # the same content: one copy for both
        self.library.update()
        first, second = (self.entry_of(name) for name in ("grant_progress_report.md", "grant_progress_report_again.md"))
        copy = self.library.copy_path(first)
        self.assertEqual(copy, self.library.copy_path(second))
        self.library.remove(first["id"])
        self.assertTrue(copy.is_file(), "still named by the other")
        self.library.remove(second["id"])
        self.assertFalse(copy.exists(), "removed by the user: its copy deleted")
        folder = self.library.folder / "copies"
        stray, fresh = folder / "0123abcd.md", folder / "4567ef01.md"
        stray.write_text("an orphan", encoding="utf-8")
        fresh.write_text("being made", encoding="utf-8")
        os.utime(stray, (0, datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp()))
        self.assertEqual(self.library.recheck()["cleaned"], 1)
        self.assertFalse(stray.exists())
        self.assertTrue(fresh.exists(), "too young to be taken for an orphan")

    def test_at_most_so_many_copies_an_update_the_existing_ones_lazily(self) -> None:
        from unittest import mock
        for n in range(5):
            self.write(f"report_{n}_grant.md", LONG + f" number {n}")
        with mock.patch("personalized_agent.learning.examples.COPIES_PER_UPDATE", 2):
            first = self.library.update()
            self.assertEqual((first["added"], first["copied"], first["copies_held"]), (5, 2, 3))
            second = self.library.update()
            self.assertEqual(second["copied"], 2, "the rest at the next update's re-check")
            third = self.library.update()
            self.assertEqual(third["copied"], 1)
        self.assertTrue(all(self.library.has_copy(one) for one in self.library.entries()))
        with mock.patch("personalized_agent.learning.examples.COPY_BYTES_PER_UPDATE", 10):
            self.write("report_9_grant.md", LONG + " number 9")
            said = self.library.update()
            self.assertEqual((said["added"], said["copied"], said["copies_held"]), (1, 0, 1), "nor so many bytes")


class OnlineFindsGoneTests(unittest.TestCase):
    """An online find's copy is its snapshot, its original address its URL: the snapshot cleaned up, the page read again;
    the entry dropped only on a clear not-found, never on a timeout."""

    URL = "https://example.org/guides/short-reply-to-an-office"

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="examples-online-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.pages = []
        self.answer = {"state": "unknown", "why": "timed out"}
        self.library = ExampleLibrary(None, None, None, self.dir / "examples",
                                      fetch=lambda url: self.pages.append(url) or dict(self.answer))
        self.kept = self.library.add_online(self.URL, "a short reply to an office", {"content_type": "email"},
                                            {"verdict": "fits", "why": "short and plain"},
                                            "Greeting. Thanks. One question. Sign-off.")

    def test_dropped_only_on_a_clear_not_found(self) -> None:
        ident = self.kept["id"]
        self.library.snapshot_path(ident).unlink()
        said = self.library.open(ident)
        self.assertIn("could not be read now", said["error"])
        self.assertIsNotNone(self.library.entry(ident), "a timeout: kept")
        self.assertEqual(self.library.recheck()["dropped"], 0)
        self.answer = {"state": "ok", "text": "Greeting. Thanks. Two questions. Sign-off.", "title": "x"}
        said = self.library.open(ident)
        self.assertIn("Two questions", said["text"], "read again from its original address")
        self.assertIn("Two questions", self.library.snapshot(ident), "its snapshot made again")
        self.library.snapshot_path(ident).unlink()
        self.answer = {"state": "gone", "why": "the page answers 404 (not found)"}
        said = self.library.open(ident)
        self.assertTrue(said["dropped"])
        self.assertIsNone(self.library.entry(ident))
        self.assertEqual(self.pages, [self.URL] * 4)

    def test_the_page_judged_by_how_it_answers(self) -> None:
        import socket
        import urllib.error
        from unittest import mock
        from personalized_agent.learning import examples

        def failing(exc):
            def urlopen(*args, **kwargs):
                raise exc
            return urlopen
        cases = [(urllib.error.HTTPError(self.URL, 404, "Not Found", {}, None), True, "gone"),
                 (urllib.error.HTTPError(self.URL, 410, "Gone", {}, None), True, "gone"),
                 (urllib.error.HTTPError(self.URL, 503, "Busy", {}, None), True, "unknown"),
                 (urllib.error.URLError(socket.timeout("timed out")), True, "unknown"),
                 (socket.timeout("timed out"), True, "unknown"),
                 (urllib.error.URLError(socket.gaierror(11001, "host not found")), True, "gone"),
                 (urllib.error.URLError(socket.gaierror(11001, "host not found")), False, "unknown")]
        for exc, network, state in cases:
            with mock.patch("urllib.request.urlopen", failing(exc)), \
                    mock.patch.object(examples, "_network_up", lambda: network):
                self.assertEqual(examples.page_state(self.URL)["state"], state, (exc, network))


class TheLessonsRoundOffTests(unittest.TestCase):
    """The library is built at the end of an update. (The lessons engine's round it once stood in for was deleted,
    2026-12-21.)"""

    def setUp(self) -> None:
        from personalized_agent.learning.service import Learning
        from personalized_agent.learning.store import LearningStore
        self.dir = Path(tempfile.mkdtemp(prefix="examples-learning-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.db = Database(self.dir / "agent.db")
        self.addCleanup(self.db.close)
        self.config = _Config()
        self.learning = Learning(self.db, self.config, None, self.dir / "data")
        self.learning.places.sessions = lambda *args, **kwargs: []
        self.learning._plan = lambda *args, **kwargs: {
            "units": [{"id": "work:made-up", "size": 0, "done_recent": True}], "reasoned": True}
        self.store = LearningStore(self.db)
        self.library = ExampleLibrary(self.db, self.config, _Small(), self.dir / "data" / "examples",
                                      places=_Places([]))
        self.learning.example_library = self.library

    def _go(self) -> dict:
        ident = self.store.save_update({"cutoff": datetime.now(timezone.utc).isoformat(), "by": "you",
                                        "state": "running", "plan": {}})
        self.learning._go(ident)
        return self.store.update(ident)

    def test_the_library_in_place_of_the_lessons(self) -> None:
        update = self._go()
        self.assertEqual(update["state"], "done")
        self.assertTrue(update["plan"]["examples_built"])
        self.assertIn("added", update["plan"]["examples"])
        self.assertIn("examples", self.learning.status())



class TheModuleAndTierTests(unittest.TestCase):

    def test_in_the_learning_and_background(self) -> None:
        from personalized_agent.common.modules import module_of
        from personalized_agent.models.usage_budget import tier_of
        self.assertEqual(module_of(TASK), "learning")
        self.assertEqual(tier_of(TASK), "background")


class InTheApplicationTests(unittest.TestCase):
    """Wired: the learning builds it, the work stage gives its matches to a session and its reviewer, the panel's
    route removes and pins."""

    def setUp(self) -> None:
        from support import TemporaryAgent
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        library = self.app.example_library
        # The file is there: one gone is dropped as it is looked for (the user, 2026-11-24).
        with zipfile.ZipFile(self.agent.dir / "funder_review_deck.pptx", "w") as deck:
            deck.writestr("ppt/slides/slide1.xml", "<a:t>" + LONG + "</a:t>")
        index = {"entries": {"ex_1": {"id": "ex_1", "key": "file:deck", "kind": "document",
                                      "where": str(self.agent.dir / "funder_review_deck.pptx"),
                                      "title": "slides for the funder's review", "tier": "user",
                                      "tags": {"content_type": "slides", "deliverable_type": "slide deck",
                                               "audience": "funder", "work_type": "presenting",
                                               "purpose": "report progress"}, "at": "2026-11-01"}},
                 "removed": {}, "pointed": {}}
        library.folder.mkdir(parents=True, exist_ok=True)
        library.path.write_text(json.dumps(index), encoding="utf-8")

    def test_wired(self) -> None:
        self.assertIs(self.app.learning.example_library, self.app.example_library)
        self.assertIs(self.app.work_stage.examples, self.app.example_library)
        # NOTHING SEARCHED BY CODE (the user, 2026-12-13: "让模型自己搜更好"): neither the reviewer nor the opening is
        # given matches - the session's worker searches (find_examples).
        said = self.app.work_stage.review_context("proj_light", work="Make the slides for the funder's review")
        self.assertNotIn("funder_review_deck.pptx", said)
        opening = self.app.work_stage._opening("proj_light", {"title": "Lighthouse", "items": [
            {"todo": "td1", "text": "Slides for the funder's review", "where": "-"}]})
        self.assertNotIn("funder_review_deck.pptx", opening)
        self.assertIn("find_examples", opening)

    def test_no_route_of_the_learning_panel_left(self) -> None:
        """NO LEARNING PANEL (the user, 2026-11-23: "现在不需要有个explicit的学习面板了。没有需要用户设置的地方"): its
        routes - the status, its changes (Pin and Remove among them), a lesson's detail, the examples - went with it;
        the library still pins and removes (above), for the code."""
        from personalized_agent.api.routes import build_routes

        routes = build_routes(self.app)
        for gone in (("GET", "/api/learning"), ("POST", "/api/learning"), ("GET", "/api/learning/unit"),
                     ("GET", "/api/learning/examples")):
            self.assertNotIn(gone, routes)
        self.assertFalse([key for key in routes if str(key[1]).startswith("/api/learning")])


from test_work_stage_review import _Run as _SessionRun, _SessionModels  # noqa: E402


class InASessionsRunTests(_SessionRun):
    """A work session's run, in this process: its worker is offered find_examples; its final reviewer is given no
    match found by code - no "does it look like the user's?" (2026-12-13) - and may open the references used."""

    def test_the_worker_and_its_reviewer(self) -> None:
        library = self.app.example_library
        library.folder.mkdir(parents=True, exist_ok=True)
        (Path(self.agent.dir) / "tide_note.md").write_text("Dear harbour master, the tide table for next week is "
                                                           "below; the survey boat leaves at seven.", encoding="utf-8")
        library.path.write_text(json.dumps({"entries": {"ex_tide": {
            "id": "ex_tide", "key": "file:tide", "kind": "document", "where": str(self.agent.dir / "tide_note.md"),
            "title": "a note to the harbour master with the tide table", "tier": "user", "at": "2026-10-01",
            "tags": {"content_type": "letter", "deliverable_type": "message", "audience": "harbour master",
                     "work_type": "correspondence", "purpose": "send the tide table"}}},
            "removed": {}, "pointed": {}}), encoding="utf-8")
        models = _SessionModels()
        run = self.start(models, final_checks=True)
        from personalized_agent.agent.work import runner as rn
        self.assertEqual(run["status"], rn.DONE, run["log"][-4:])
        worker_tools = {spec.name for spec in (models.quick[0].tools or [])}
        self.assertIn("find_examples", worker_tools)
        shown = models.final[0].messages[0]["content"]
        self.assertNotIn("tide_note.md", shown, "the reviewer is given no match found by code (2026-12-13)")
        self.assertIn("find_examples", {spec.name for spec in (models.final[0].tools or [])})


class TheDesignLoopTests(unittest.TestCase):

    def test_none_of_the_users_own_chosen_is_said_and_nothing_searched_by_code(self) -> None:
        from personalized_agent.agent.work_stage.design import DesignLoop

        class _Finder:
            def find(self, what, occasion="", most=4):
                return [{"id": "ex_1", "where": "deck.pptx", "title": "the funder's deck"}]

        folder = Path(tempfile.mkdtemp(prefix="examples-design-"))
        self.addCleanup(shutil.rmtree, folder, True)
        loop = DesignLoop(folder, {}, readable=lambda path: Path(path), own=lambda path: True,
                          check_url=lambda url: None, save=lambda: None, examples=_Finder())
        said = loop({"action": "begin", "path": "talk.pptx", "kind": "slides", "spec": "Ten slides, plain.",
                     "examples": [{"where": "https://example.org/a", "why": "clean", "borrows": "layout",
                                   "whose": "online"},
                                  {"where": "https://example.org/b", "why": "dense", "borrows": "density",
                                   "whose": "online"}]})
        self.assertNotIn("the_users_own_examples", said, "the model searches itself (2026-12-13)")
        self.assertIn("find_examples", said["said"])


if __name__ == "__main__":
    unittest.main()
