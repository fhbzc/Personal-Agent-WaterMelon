"""New words when a work run is continued: a finished run goes on only with words saying what to do next, and the
route passes the words as said. (An AMENDED CONTRACT for the line - drafted by the work agent, checked by the
reviewer, its words kept in it, done work opened again, the contract in force shown - went with the thorough way,
2026-12-16: "thorough 可以都删掉". New words join the quick agent's task as said.)"""

from __future__ import annotations

import unittest

from test_work_quick import _Quick
from test_work_versions import _Request, _RunsBase

WORDS = ("Also put a title line at the top of notes.md - the style is at "
         "https://style.example.org/guide/titles\nKeep everything else as it is.")


class AFinishedRunGoesOnWithWordsTests(_RunsBase):
    """A finished run is carried on from where it finished - a new task on
    top of what is done - but only with words saying what to do next."""

    def test_finished_with_nothing_said_is_refused(self) -> None:
        run, _folder = self._run(_Quick())
        self.assertEqual(run["status"], "done")
        entry = [one for one in self.app.work.runs(self.unit["id"])
                 if one["id"] == run["id"]][0]
        self.assertTrue(entry["extendable"])
        self.assertFalse(entry["continuable"])
        said = self.app.work.continue_run(run["id"], self.unit, {}, instruction="  ")
        self.assertIn("say what to do next", said["error"])


class TheContinueRouteTests(_RunsBase):

    def test_the_route_passes_the_words(self) -> None:
        run, _folder = self._run(_Quick())
        seen = {}

        def continue_run(run_id, unit, limits=None, packages=None, from_version="",
                         instruction="", sound=False):
            seen.update(run=run_id, from_version=from_version, instruction=instruction)
            return {"run": run_id}

        self.app.work.continue_run = continue_run
        self.routes[("POST", "/api/work/continue")](_Request({
            "run": run["id"], "from_version": "v2",
            "instruction": "  " + WORDS + " " * 3 + "x" * 5000}))
        self.assertEqual(seen["from_version"], "v2")
        self.assertTrue(seen["instruction"].startswith(WORDS))
        self.assertEqual(len(seen["instruction"]), 4000)


if __name__ == "__main__":
    unittest.main()
