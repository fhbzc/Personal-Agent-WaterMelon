"""The Experience debugger's single model makes no slides - drawn or in words - and its turns' versions are named by
the commit it wrote. (Each version's SLIDES - drawn by the builder behind the work, the deck of the results, old decks
rendered - went with the thorough way, 2026-12-16: "thorough 可以都删掉".)"""

from __future__ import annotations

import json
import unittest
from pathlib import Path


class TheSingleModelDrawsNoneTests(unittest.TestCase):
    """The Experience debugger's single model makes no slides - drawn or in
    words - and its turns' versions are named by the commit it wrote."""

    def test_no_slides_and_turns_named_by_their_commits(self) -> None:
        from test_experience_debugger import _DebuggerBase, _Models

        class _Commits(_Models):
            def invoke(self, request, role=""):
                reply = super().invoke(request, role)
                if "on your own" in (request.system or "") and reply.text:
                    said = json.loads(reply.text)
                    said["commit"] = {"title": f"Add alone.md, turn {self.alone_answers}",
                                      "body": ["alone.md: made alone"]}
                    reply.text = reply.raw_content = json.dumps(said)
                return reply

        class _Case(_DebuggerBase):
            def runTest(self):
                pass

        case = _Case()
        case.setUp()
        try:
            models = _Commits(alone_turns=2)
            case.app.work.models = models
            project = case._project()
            case._start(project, "single", instruction="write the short notes")
            row = case._finished(project, "single")
            versions = case.app.work.versions(row["id"])["versions"]
            self.assertTrue(versions)
            self.assertFalse(any("MAKE THE PROGRESS SLIDES" in json.dumps(one.messages)
                                 for one in models.asked))
            self.assertFalse((Path(row["folder"]) / "runs" / row["id"] / "slides").exists())
            turn = [one for one in versions if one["kind"] == "turn"][0]
            self.assertEqual(turn["message"]["title"], "Add alone.md, turn 1")
            self.assertEqual((turn["round"], turn["message"]["body"]),
                             (1, ["alone.md: made alone"]))
        finally:
            case.tearDown()


if __name__ == "__main__":
    unittest.main()
