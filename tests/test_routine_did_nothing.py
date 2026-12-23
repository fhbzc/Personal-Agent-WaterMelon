"""A ROUTINE'S RUN THAT DID NOTHING, AND "IT MADE" (the user, 2026-12-16, a routine that found nothing new still popped
"... is done / It made: <its own title>"):
- "例行任务跑完如果什么都没做，就不弹窗，只在记录里留一行" - "可以的": not said in the side chat, the side panel told without words;
  kept in its own conversation, and handed to the notification model as any run is;
- '"It made" 只列真正做出来的文件或消息；只有它自己的报告时就不写这一行' - "可以的": its own report (handed as an answer) is
  never what it made - its report's first lines instead. Made up."""

from __future__ import annotations

import unittest
from unittest import mock

from support import TemporaryAgent

REPORT = "Nothing sent: no new commit on main since the last letter.\n\n- Checked at 22:01."


class _Works(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.works = self.app.chat_work
        self.thread = self.app.side_conversation()
        self.runs = {}
        mock.patch.object(self.app.work, "run", side_effect=lambda ident: self.runs.get(ident)).start()
        self.addCleanup(mock.patch.stopall)
        self.in_chat, self.notified, self.told = [], [], []
        mock.patch.object(self.works, "_in_chat", side_effect=lambda row, words, kind, opens=None:
                          self.in_chat.append(words) or {"id": "msg_x"}).start()
        mock.patch.object(self.works, "_notify", side_effect=lambda row, said, words, status="done":
                          self.notified.append(words)).start()
        mock.patch.object(self.works, "_tell", side_effect=lambda ident, **more: self.told.append(more)).start()

    def _run(self, ident, handed, changed=(), folder=""):
        self.runs[ident] = {"id": ident, "status": "done", "folder": folder,
                            "plan": {"handed": handed, "changed_files": list(changed)}, "final": {"answer": REPORT}}

    def _row(self, ident, routine="task_tides"):
        self.app.db.execute("INSERT INTO chat_works (id, draft_id, title, created_at, routine, thread) "
                            "VALUES (?, ?, ?, ?, ?, ?)", (ident, "draft_" + ident, "Tell the crew of new tide tables",
                                                          "2026-12-16T22:00:00+00:00", routine, self.thread))
        return dict(self.app.db.query_one("SELECT * FROM chat_works WHERE id = ?", (ident,)))

    def _said(self, run, deliverables):
        return {"state": "done", "run": run, "deliverables": deliverables, "report": REPORT,
                "report_lines": "Nothing sent: no new commit on main since the last letter."}


class ARoutineThatDidNothingIsNotPopped(_Works):
    def test_only_its_report_handed_no_pop_no_words_to_the_side_panel(self) -> None:
        self._run("run_quiet", [{"kind": "answer", "title": "Tell the crew of new tide tables", "text": REPORT}])
        row = self._row("cw_quiet")
        self.works._said_done(row, self._said("run_quiet", [{"kind": "answer", "title": row["title"]}]))
        self.assertEqual(self.in_chat, [], "not said in the side chat")
        self.assertEqual(self.told, [{}], "the side panel told without words")
        self.assertEqual(len(self.notified), 1, "the notification model still decides")
        self.assertIn("Nothing sent", self.notified[0])
        self.assertTrue(self.works._row("cw_quiet")["done_told"])

    def test_a_routine_that_sent_something_is_said(self) -> None:
        self._run("run_sent", [{"kind": "message", "title": "To Wren: the new tide tables"},
                               {"kind": "answer", "title": "Tell the crew of new tide tables"}])
        row = self._row("cw_sent")
        self.works._said_done(row, self._said("run_sent", [{"kind": "message", "title": "To Wren: the new tide tables"},
                                                           {"kind": "answer", "title": row["title"]}]))
        self.assertEqual(len(self.in_chat), 1)
        self.assertIn("It made: To Wren: the new tide tables", self.in_chat[0])
        self.assertNotIn("Tell the crew of new tide tables, ", self.in_chat[0], "never its own report")

    def test_a_file_changed_or_a_card_approved_is_doing_something(self) -> None:
        self._run("run_file", [{"kind": "answer", "title": "x"}], changed=["tides.md"])
        self.assertFalse(self.works._did_nothing(self._row("cw_file"), self._said("run_file", [])))
        self._run("run_card", [{"kind": "answer", "title": "x"}])
        self.app.db.execute("INSERT INTO action_requests (id, kind, what, run, status, fingerprint, created_at, "
                            "expires_at) VALUES ('areq_t', 'send', 'post the table', 'run_card', 'used', 'fp_t', "
                            "'2026-12-16T22:00:00+00:00', '2026-12-17T22:00:00+00:00')")
        self.assertFalse(self.works._did_nothing(self._row("cw_card"), self._said("run_card", [])))

    def test_its_report_md_in_its_own_folder_is_no_change(self) -> None:
        # The user, 2026-12-18: "判断时不算它自己的 report.md" - a routine that keeps its report there.
        import os
        folder = os.path.join(str(self.agent.dir), "agent_work", "Tide tables 2026-12-18 1900")
        self._run("run_md", [], changed=[os.path.join(folder, "report.md")], folder=folder)
        self.assertTrue(self.works._did_nothing(self._row("cw_md"), self._said("run_md", [])))
        # another file beside it, or a report.md somewhere else, is a change
        self._run("run_md2", [], changed=[os.path.join(folder, "report.md"), os.path.join(folder, "tides.csv")],
                  folder=folder)
        self.assertFalse(self.works._did_nothing(self._row("cw_md2"), self._said("run_md2", [])))
        self._run("run_md3", [], changed=[os.path.join(folder, "notes", "report.md")], folder=folder)
        self.assertFalse(self.works._did_nothing(self._row("cw_md3"), self._said("run_md3", [])))

    def test_a_task_from_the_chat_or_a_stopped_run_is_said_as_before(self) -> None:
        self._run("run_task", [{"kind": "answer", "title": "x"}])
        self.assertFalse(self.works._did_nothing(self._row("cw_task", routine=""), self._said("run_task", [])))
        stopped = dict(self._said("run_task", []), state="stopped", why="the user stopped it")
        self.assertFalse(self.works._did_nothing(self._row("cw_stop"), stopped))


class ARoutinesWordIsInTheNotifications(unittest.TestCase):
    """The user, 2026-12-18: "例行任务真做了事的时候，那条消息发到通知里，不进主 chat" - and the page told where."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.works = self.app.chat_work

    def _row(self, ident, routine, from_chat=""):
        self.app.db.execute("INSERT INTO chat_works (id, draft_id, title, created_at, routine, from_chat) "
                            "VALUES (?, ?, ?, ?, ?, ?)", (ident, "draft_" + ident, "Tell the crew of new tide tables",
                                                          "2026-12-18T22:00:00+00:00", routine, from_chat))
        return dict(self.app.db.query_one("SELECT * FROM chat_works WHERE id = ?", (ident,)))

    def test_a_routines_word_in_the_notifications_a_chats_work_in_its_chat(self) -> None:
        said = self.works._in_chat(self._row("cw_r", "task_tides"), "Tide tables is done", "chat_work_done")
        self.assertEqual(said["conversation_id"], self.app.notes_conversation())
        self.assertNotEqual(said["conversation_id"], self.app.side_conversation())
        chat = self.app.side_conversation()
        asked = self.works._in_chat(self._row("cw_c", "", from_chat=chat), "Tide tables is done", "chat_work_done")
        self.assertEqual(asked["conversation_id"], chat)

    def test_the_page_told_the_notifications_conversation(self) -> None:
        row = self._row("cw_r2", "task_tides")
        message = self.works._in_chat(row, "Tide tables is done", "chat_work_done")
        told = []
        with mock.patch.object(self.app.side_events, "tell", side_effect=lambda kind, **said: told.append(said)):
            self.works._tell("cw_r2", said="Tide tables is done", message=message)
        self.assertEqual(told[-1]["conversation"], self.app.notes_conversation())
        self.assertEqual(told[-1]["message"], message["id"])


class ItMadeIsNeverItsOwnReport(_Works):
    def test_only_its_report_the_reports_first_lines(self) -> None:
        line = self.works._made_line(self._said("r", [{"kind": "answer", "title": "Tell the crew"}]), "")
        self.assertNotIn("It made", line)
        self.assertEqual(line, "Nothing sent: no new commit on main since the last letter.")

    def test_what_it_made_named_without_its_report(self) -> None:
        line = self.works._made_line(self._said("r", [{"kind": "file", "title": "tides.md"},
                                                      {"kind": "answer", "title": "Tell the crew"}]), "")
        self.assertEqual(line, "It made: tides.md")


if __name__ == "__main__":
    unittest.main()
