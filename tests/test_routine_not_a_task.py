"""Routine is not a task. The review that writes a state says when it is the
part of a day that is no piece of work - meals, rest, a video, a chat with a
friend - and the grouping leaves those out: grouped with the rest, they made
tasks of their own and took work into them."""

from __future__ import annotations

import unittest

from support import TemporaryAgent

WORK = [("They are rebuilding the replication package for the soil paper.",
         "The census fetch script and the figure notebook."),
        ("They are fixing the replication code for the soil paper.",
         "The weighting step in the fetch script."),
        ("They are checking the replication figures against the soil paper.",
         "The figure notebook against the published figures."),
        ("They are still rebuilding the soil paper's replication package.",
         "More of the census fetching."),
        ("They are working through the soil paper's replication scripts.",
         "fetch.py and the notebook again."),
        ("They are rerunning the replication package for the soil paper.",
         "The whole package end to end.")]
ROUTINE = [("They are watching cooking videos.", "One video after another."),
           ("They are having lunch and reading the news.", "A news site."),
           ("They are chatting with a friend about the weekend.", "A chat app."),
           ("They are watching another cooking video.", "More videos."),
           ("They are resting with music on.", "A music player."),
           ("They are reading the evening news.", "The same news site.")]


LEISURE = [("They are watching a cooking routine on a food channel.", "One video after another."),
           ("They are watching another cooking routine.", "More videos."),
           ("They are watching a baking routine this evening.", "A long video."),
           ("They are watching cooking routines after dinner.", "Videos, one by one."),
           ("They are watching a pasta routine.", "A short video."),
           ("They are watching a cooking routine again.", "The same channel.")]


class TheReviewSaysWhichIsRoutineTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app

    def tearDown(self) -> None:
        self.agent.cleanup()

    def test_asked_for_and_kept(self) -> None:
        from personalized_agent.heartbeat.core.heartbeat import STEP_PROMPTS
        # In the answer's own shape - a field only described above is one a
        # model leaves out - and defined in full in the instruction.
        self.assertIn('"kind": "work, leisure or routine"', STEP_PROMPTS["step_state"]["returns"])
        asked = STEP_PROMPTS["step_state"]["instruction"]
        self.assertIn('Give every state a "kind"', asked)
        self.assertIn('"kind": "routine"', asked)
        self.assertIn('"leisure"', asked)
        written = self.app.heartbeat._write_states("task_1", [
            {"title": "They are having lunch.", "detail": "A meal.",
             "kind": "Routine", "minutes": 20},
            {"title": "They are writing the soil paper.", "detail": "Section 3.",
             "kind": "work", "minutes": 40},
            {"title": "They are watching cooking videos.", "detail": "Videos.",
             "kind": "leisure", "minutes": 30},
            {"title": "They are reading.", "detail": "Something.", "minutes": 5}])
        kinds = [self.app.states.get(one["id"]).metadata.get("kind") for one in written]
        # As said - and none where nothing was said, told apart from work.
        self.assertEqual(kinds, ["routine", "work", "leisure", None])


if __name__ == "__main__":
    unittest.main()
