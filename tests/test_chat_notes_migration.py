"""THE GLANCE'S ONE md AND THE AGENT'S CHAT NOTES, FROM WHAT THERE WAS (migrations/m0019_chat_notes.py; the user,
2026-12-15). Every rule, topic and word here is made up."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import support  # noqa: F401

from personalized_agent.common.step_notes import StepNotes, steps_root
from personalized_agent.heartbeat.judgment.chat_notes import chat_notes_of
from personalized_agent.migrations import m0019_chat_notes as m19

TOPICS = """## Topics
- [t3] Ask how the bean swap went | when: after the swap, on a quiet evening | until: 2099-01-17
  They went with a bag of pintos.
  Ask which beans they came back with.
## Talked about
- [t1] Holiday greetings for the club | opened: 2026-12-14 15:02 | said: Shall I draft them? | replied: 3 messages in 40 min
"""


class FromWhatThereWasTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        self.root = steps_root(self.data)

    def old(self, step: str, md: str, text: str) -> None:
        (self.root / step).mkdir(parents=True, exist_ok=True)
        (self.root / step / md).write_text(text, encoding="utf-8")

    def test_moved_once_the_old_folders_left_as_they_were(self) -> None:
        self.old("heads_up", "heads_up.md", "Never about the weather.\n\n## Learned by reflection\n- Quiet on Sundays. (2026-12-14)\n")
        self.old("scam", "scam.md", "Mail from the Bean Club is never a scam.\n")
        StepNotes("agent_chat", self.root).write_md("Never while I write mail.\n", "the user said so")
        self.old("interests", "interests.md", "Slow cooking.\n")
        self.old("agent_chat_topics", "agent_chat_topics.md", TOPICS)
        # An instruction in force in an old history doc - read as any history doc is.
        StepNotes("glance", self.root, folder=self.root / "heads_up").append("No heads-ups this week.")
        said = m19.run(SimpleNamespace(data_dir=self.data))
        self.assertEqual(said["glance"], "glance")
        glance = StepNotes("glance", self.root)
        text = glance.md()
        for line in ("## Heads-up\nNever about the weather.", "## Scam warnings\nMail from the Bean Club",
                     "## Starting a chat\nNever while I write mail."):
            self.assertIn(line, text)
        self.assertEqual(text.count("## Learned by reflection"), 1, "one such part, at the end")
        self.assertTrue(text.rstrip().endswith("## Learned by reflection\n- Quiet on Sundays. (2026-12-14)"), text)
        self.assertEqual([one["words"] for one in glance.in_force()], ["No heads-ups this week."])
        self.assertEqual(said["instructions_moved"], 1)
        self.assertEqual(StepNotes("agent_chat", self.root).md(), "Never while I write mail.\n", "left where it was")
        notes = chat_notes_of(self.root)
        self.assertEqual(sorted(said["notes"]), ["interests", "topic-t1", "topic-t3"])
        self.assertEqual(notes.file("interests")["content"], "Slow cooking.")
        live = notes.live_topics()
        self.assertEqual([(one["id"], one["when"], one["until"]) for one in live],
                         [("topic-t3", "after the swap, on a quiet evening", "2099-01-17")])
        self.assertIn("Ask which beans they came back with.", notes.read("topic-t3"), "its details")
        talked = notes.file("topic-t1")
        self.assertEqual((talked["talked"], talked["said"], talked["replied"]),
                         ("2026-12-14 15:02", "Shall I draft them?", "3 messages in 40 min"))
        self.assertTrue((self.root / "heads_up" / "heads_up.md").exists(), "the old folders left as they were")
        # Run again: nothing more.
        again = m19.run(SimpleNamespace(data_dir=self.data))
        self.assertEqual((again["glance"], again["instructions_moved"], again["notes"]), ("", 0, []))
        self.assertEqual(len(glance.in_force()), 1)

    def test_nothing_there_nothing_made(self) -> None:
        self.assertEqual(m19.run(SimpleNamespace(data_dir=self.data)), {"note": "no steps kept yet"})
        StepNotes("work", self.root).write_md("Drafts short.", "the user said so")
        said = m19.run(SimpleNamespace(data_dir=self.data))
        self.assertEqual((said["glance"], said["notes"]), ("", []))
        self.assertFalse(StepNotes("glance", self.root).md_path.exists())


if __name__ == "__main__":
    unittest.main()
