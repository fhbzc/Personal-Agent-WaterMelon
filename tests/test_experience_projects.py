"""A work's folders: several may be granted, each taken back.

(The projects the user made of their folders in the Experience tab - called by their names, their description
kept where reading the folders never rewrote it and given to both agents verbatim, several folders, Remove - and
their tests went with them, 2026-12-15: "你检查一下能不能删", after "我现在没有work 页面了，删掉": nothing made
one any more, none was left.)"""

from __future__ import annotations

import unittest

from support import TemporaryAgent


class SeveralFoldersTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        self.one = self.agent.dir / "slides"
        self.two = self.agent.dir / "data"
        for folder in (self.one, self.two):
            folder.mkdir()

    def tearDown(self) -> None:
        self.agent.cleanup()

    def test_the_work_may_be_granted_several_folders_each_taken_back(self) -> None:
        unit = "proj_x"
        self.assertNotIn("error", self.app.work.grant(unit, str(self.one)))
        self.assertNotIn("error", self.app.work.grant(unit, str(self.two)))
        self.assertEqual(len(self.app.work.folders(unit)), 2)
        self.app.work.revoke(unit, str(self.one.resolve()))
        self.assertEqual(self.app.work.folders(unit), [str(self.two.resolve())])


if __name__ == "__main__":
    unittest.main()
