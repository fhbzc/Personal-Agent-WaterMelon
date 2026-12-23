"""What a path in a sentence is read as.

(The tests of a project's workspace read for its stages - confined, read only, never a secret, read in parts,
asked again for fewer stages - of a folder the user added or made a project of, of the old reading cut short and
of the stage writer's kept prompts went with that code, 2026-12-15: "你检查一下能不能删", after "我现在没有work
页面了，删掉".)"""

from __future__ import annotations

import unittest


class PathsInASentenceTests(unittest.TestCase):
    """Only what a path is read as. How work is grouped is not asked here."""

    def _files(self, said: str):
        from personalized_agent.heartbeat.states import workspace
        return workspace.read([said]).get("files")

    def test_a_chinese_mark_ends_it(self) -> None:
        self.assertEqual(self._files("打开了 /home/me/agentpedia/notes.md，然后继续"),
                         ["/home/me/agentpedia/notes.md"])

    def test_a_bracket_with_no_partner_ends_it(self) -> None:
        self.assertEqual(self._files("看 /home/me/agentpedia/（含 agent 的部分"),
                         ["/home/me/agentpedia"])
        self.assertEqual(self._files("（见 /home/me/agentpedia/a.md）"),
                         ["/home/me/agentpedia/a.md"])

    def test_a_folder_keeps_the_brackets_of_its_name(self) -> None:
        self.assertEqual(self._files("C:\\论文（终稿）\\a.docx"), ["c:/论文（终稿）/a.docx"])
        self.assertEqual(self._files("C:\\work\\file(1).pdf"), ["c:/work/file(1).pdf"])
        self.assertEqual(self._files("C:\\书【二】\\《序》.docx"), ["c:/书【二】/《序》.docx"])

    def test_a_home_relative_path_is_a_path(self) -> None:
        self.assertEqual(self._files("me@cluster:~/tide_tables/run.py"),
                         ["/home/~/tide_tables/run.py"])
