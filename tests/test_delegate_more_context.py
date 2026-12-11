"""WHAT A PIECE OF WORK HANDED OVER IS GIVEN, BESIDE THE RECORDS FOUND (the user, 2026-11-08):
a person's exchanges on its subject ("人名+工作"); what was said of it in the chat, learned of it,
other work on it, mail on it, the calendar and reminders on it ("收集时加上这几个来源"); the user's
own lessons that bear on it; and work handed over from the chat ("chat里要能add work"). Everything
here is made up."""

from __future__ import annotations

import json
import unittest
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.agent.work import delegate as dl

WORDS = ["Tidewatch", "tide gauge dashboard", "harbour sensor migration", "calibration report"]


class TheSubjectTests(unittest.TestCase):

    def test_its_own_words_or_two_of_the_rest(self) -> None:
        strong, rest = dl.topic_words(WORDS)
        self.assertIn("tidewatch", strong)
        self.assertNotIn("report", strong | rest, "too common to tell a subject by")
        self.assertTrue(dl.on_topic("The Tidewatch launch notes", strong, rest))
        self.assertTrue(dl.on_topic("harbour sensor swap planned", strong, rest), "two of the rest")
        self.assertFalse(dl.on_topic("Reviewed conference submissions for Ada", strong, rest))
        self.assertFalse(dl.on_topic("a harbour picnic", strong, rest), "one of the rest is not enough")


class MoreContextTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.db = self.app.db

    def _draft(self, **options):
        return {"id": "draft_x", "source": "delegate", "text": "", "options": options}

    def test_a_persons_exchanges_on_the_work_first_and_a_few_latest_beside(self) -> None:
        for n, (title, at) in enumerate([
                ("Ada Quill sent the Tidewatch calibration plan", "2026-11-01T10:00:00+00:00"),
                ("Ada Quill asked about the harbour sensor migration", "2026-11-02T10:00:00+00:00"),
                ("Ada Quill reviewed conference submissions", "2026-11-03T10:00:00+00:00"),
                ("Ada Quill booked the department picnic", "2026-11-04T10:00:00+00:00")]):
            self.db.execute("INSERT INTO states (id, title, detail, starts_at, ends_at, source, about, "
                            "created_at, updated_at) VALUES (?, ?, '', ?, ?, 'screen', 'user', ?, ?)",
                            (f"s{n}", title, at, at, at, at))
        drafts = self.app.drafts
        said = drafts._person("Ada Quill", topic=WORDS)
        titles = [one["title"] for one in said["exchanges"]]
        self.assertIn("Ada Quill sent the Tidewatch calibration plan", titles)
        self.assertIn("Ada Quill asked about the harbour sensor migration", titles)
        self.assertEqual(len(titles), dl.LEAST_EXCHANGES, "two on it, the latest one besides")
        self.assertIn("Ada Quill booked the department picnic", titles)
        self.assertNotIn("Ada Quill reviewed conference submissions", titles)
        self.assertEqual(len(drafts._person("Ada Quill")["exchanges"]), 4, "with no subject: all, as before")

    def test_said_learned_other_work_mail_calendar_and_reminders_on_it(self) -> None:
        db = self.db
        db.execute("INSERT INTO conversations (id, created_at, title) VALUES ('c1', '2026-11-01', 't')")
        db.execute("INSERT INTO messages (id, conversation_id, created_at, role, content) VALUES "
                   "('m1', 'c1', '2026-11-01T09:00', 'user', 'For Tidewatch we need a public demo before December')")
        db.execute("INSERT INTO messages (id, conversation_id, created_at, role, content) VALUES "
                   "('m2', 'c1', '2026-11-01T09:01', 'assistant', 'I wrote a plan for the Tidewatch demo')")
        db.execute("INSERT INTO messages (id, conversation_id, created_at, role, content) VALUES "
                   "('m3', 'c1', '2026-11-01T09:02', 'user', 'what is the weather like')")
        db.execute("INSERT INTO learn_cases (id, unit_id, title, looks_like, created_at, updated_at) "
                   "VALUES ('C-1', 'u', 'Tidewatch dashboard web app', 'A Next.js site', '2026', '2026')")
        db.execute("INSERT INTO learn_cases (id, unit_id, title, looks_like, created_at, updated_at) "
                   "VALUES ('C-2', 'u', 'A cookbook', 'recipes', '2026', '2026')")
        db.execute("INSERT INTO work_runs (id, unit_id, unit_name, folder, status, instruction, plan, "
                   "log, final, started_at, updated_at) VALUES ('r1', 'u1', 'Invite Ada to the Tidewatch "
                   "review', 'C:/agent_work/invite', 'done', '', '{}', '[]', ?, '2026-11-01', '2026-11-01')",
                   (json.dumps({"answer": "The invite is drafted."}),))
        db.execute("CREATE TABLE IF NOT EXISTS work_mail_pages (url TEXT, site TEXT, title TEXT, "
                   "first_seen TEXT, last_seen TEXT, visits INTEGER, people TEXT, read TEXT)")
        db.execute("INSERT INTO work_mail_pages (url, title, last_seen) VALUES "
                   "('https://mail.example/1', 'tidewatch - inbox', '2026-11-02')")
        db.execute("INSERT INTO scheduled_tasks (id, title, description, created_at, scheduled_at, "
                   "status, execution_type) VALUES ('t1', 'Harbour sensor migration call', 'with Ada', "
                   "'2026-11-01', '2026-11-10T15:00', 'pending', 'reminder')")
        db.execute("INSERT INTO notifications (id, created_at, kind, title, message) VALUES "
                   "('n1', '2026-11-03', 'proactive', 'Check the Tidewatch nightly run', 'it ran at 8')")
        more = self.app.drafts._more_found(WORDS, self._draft())
        self.assertEqual([one["who"] for one in more["said_in_chat"]], ["user", "agent"])
        # What the work's reading learned is no longer gathered (2026-11-24: "只需要留着example library和learning from my
        # feedback就行了").
        self.assertNotIn("learned", more)
        self.assertEqual(more["other_works"][0]["folder"], "C:/agent_work/invite")
        self.assertIn("drafted", more["other_works"][0]["report"])
        self.assertEqual(more["mail"][0]["title"], "tidewatch - inbox")
        self.assertEqual(more["calendar"][0]["title"], "Harbour sensor migration call")
        self.assertEqual(more["reminders"][0]["title"], "Check the Tidewatch nightly run")
        told = "\n".join(dl.more_found_lines(dict(more)))
        self.assertNotIn("WHAT WAS LEARNED OF THE USER'S WORK ON IT", told)
        for heading in ("WHAT WAS SAID OF IT IN THE CHAT", "OTHER WORK DONE ON THE SAME SUBJECT", "THE USER'S MAIL THREADS ON IT",
                        "ON THE USER'S CALENDAR"):
            self.assertIn(heading, told)
        self.assertIn("C:/agent_work/invite", told)
        self.assertNotIn("RULES AND WAYS", told, "no lessons (2026-12-08)")

    def test_no_lessons_read_for_a_work(self) -> None:
        """2026-12-08: "lessons应该是被完全弃用了"."""
        self.assertFalse(hasattr(self.app.drafts, "_lessons_for"))
        self.assertFalse(hasattr(dl, "LESSON_KINDS"))


class FromTheChatTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def test_work_handed_over_from_the_chat_starts_by_itself(self) -> None:
        spec = next(one for one in self.app.agent.tools.specs if one.name == "assign_work")
        # Said generally (the user, 2026-11-23: "相对复杂的，或者需要context的task都要进work assigned").
        self.assertIn("relatively complex OR that needs context gathered", spec.description)
        calls = []
        drafts = self.app.drafts
        with mock.patch.object(drafts, "compose", lambda i, w, t="": calls.append(("compose", w, t))
                               or {"draft": {}}), \
                mock.patch.object(drafts, "start_apart", lambda i, plan=None, folders=None, options=None:
                                  calls.append(("start", plan, options)) or {"starting": True}):
            said = self.app.agent.tools.call("assign_work", {"instruction": "Write the Tidewatch "
                                                                            "calibration report",
                                                             "title": "Calibration report"})
        draft = drafts.get(said["assigned"])
        self.assertEqual(draft["source"], "chat")
        self.assertEqual(calls[0], ("compose", "Write the Tidewatch calibration report",
                                    "Calibration report"))
        self.assertEqual(calls[1][0], "start", "started, nothing more to approve")
        # The Overview going away: not named (the user, 2026-11-23).
        self.assertIn("when it is done are said here in this chat - not in Work", said["said"])
        self.assertIn("error", self.app.agent.tools.call("assign_work", {"instruction": " "}))

    def _assign(self, **args):
        drafts = self.app.drafts
        with mock.patch.object(drafts, "compose", lambda i, w, t="": {"draft": {}}), \
                mock.patch.object(drafts, "start_apart", lambda i, plan=None, folders=None, options=None:
                                  {"starting": True}):
            return self.app.agent.tools.call("assign_work", dict({"instruction": "Draft Lin Yue's letter"}, **args))

    def test_every_work_from_the_chat_hangs_on_a_thing_and_is_not_handed_over_twice(self) -> None:
        """The user, 2026-11-27: "work 挂 thing ... 可以的" - one letter was drafted twice, from the chat and by its
        thing's session; and the chat could not find a work."""
        from personalized_agent.agent.things.works import works_of
        thing = self.app.things.add("Lin Yue's recommendation letter", type_="recommendation letter request")
        said = self._assign(thing=thing["id"])
        self.assertEqual(said["thing"], thing["id"])
        row = self.app.db.query_one("SELECT project FROM chat_works WHERE id = ?", (said["work"],))
        self.assertEqual(row["project"], thing["id"])
        [work] = works_of(self.app, thing["id"])
        self.assertEqual((work["kind"], work["state"]), ("from the chat", "starting"))
        again = self._assign(thing=thing["id"])
        self.assertTrue(again.get("already"), again)
        self.assertNotIn("assigned", again)
        # Its work stage leaves it to that work.
        self.assertIn("Lin Yue's letter", self.app.work_stage.chat_work_on(thing["id"], ""))
        # None named: one made for it, for a session.
        lone = self._assign(instruction="Summarise the orchard survey")
        made = self.app.things.get(lone["thing"])
        self.assertEqual((made["source"], made["class"], made["status"]), ("chat", "session", "open"))

    def test_the_things_works_are_listed_with_their_instructions_link(self) -> None:
        from personalized_agent.agent.things import works
        thing = self.app.things.add("Lin Yue's recommendation letter")
        run = {"id": "run_abc123def456", "status": "done", "plan": {"handed": [{"kind": "file", "title": "Letter"},
                                                                              {"kind": "email", "title": "Cover"}]}}
        with mock.patch.object(self.app.work, "run", lambda ident: run if ident == run["id"] else None), \
                mock.patch.object(self.app.work, "run_going", lambda _ident: False):
            self.app.work_activity.add({"work": "Letter", "project": thing["id"], "run": run["id"],
                                        "title": "Lin Yue's letter: both drafts ready", "needs": "look"})
            [one] = works.works_of(self.app, thing["id"])
            # Found with the one search, its works shown (the user, 2026-11-28: "我觉得应该收拢search").
            listed = self.app.agent.tools.call("search_context", {"words": "Lin Yue", "kinds": ["thing"],
                                                                  "show": ["works"]})
        self.assertEqual(one["open"], "agent://instructions/run_abc123def456/0")
        self.assertEqual((one["kind"], one["made"]), ("its work session", ["Letter", "Cover"]))
        self.assertEqual(listed["found"][0]["works"][0]["open"], one["open"])
        self.assertTrue(works.LINK_SHAPE.match(one["open"]))

    def test_a_work_from_the_chat_waiting_gives_its_instructions_link_too(self) -> None:
        """The user, 2026-12-02: waiting on the user to send its draft, no link was given - "C ... 这个就行"."""
        from personalized_agent.agent.things import works
        thing = self.app.things.add("Ada's June talk")
        said = self._assign(thing=thing["id"])
        run = {"id": "run_feed12345678", "status": "waiting", "plan": {"handed": [{"kind": "email", "title": "Draft"}]}}
        with mock.patch.object(self.app.chat_work, "state",
                               lambda row: {"id": said["work"], "run": run["id"], "state": "waiting", "title": "Draft"}),                 mock.patch.object(self.app.work, "run", lambda ident: run if ident == run["id"] else None):
            [one] = works.works_of(self.app, thing["id"])
        self.assertEqual((one["state"], one["made"]), ("waiting", ["Draft"]))
        self.assertEqual(one["open"], "agent://instructions/run_feed12345678/0")

    def test_the_chat_keeps_its_memory_without_being_asked_and_no_lessons(self) -> None:
        # No lesson tools in the chat (the user, 2026-11-22): what it learns goes to its memory.
        names = {one.name for one in self.app.agent.tools.specs}
        self.assertNotIn("lesson_add", names)
        spec = next(one for one in self.app.agent.tools.specs if one.name == "memory_write")
        self.assertIn("WITHOUT BEING ASKED", spec.description)


if __name__ == "__main__":
    unittest.main()
