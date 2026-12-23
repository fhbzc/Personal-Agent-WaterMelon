"""TOLD A THING ONCE (2026-10-24, from a real run's calls): the user's description not when it is their instruction
word for word. No model is called; the work is made up."""

from __future__ import annotations

import unittest

from personalized_agent.agent.work.runner import Run


# (The reviewer told a thing once in its context - its draft, its word list, what was learned, the pointer to the
# cases - went with the thorough way, 2026-12-16: "thorough 可以都删掉". The user's description, not given when it is
# their instruction word for word, is still the quick agent's.)


class TheDescriptionTests(unittest.TestCase):

    def test_not_when_it_is_the_instruction(self) -> None:
        run = Run.__new__(Run)
        run.instruction = "write the notes\n"
        run._description = lambda: "write  the notes"
        self.assertEqual(run._description_text(), "")
        run._description = lambda: "Notes for the lab, kept weekly."
        self.assertEqual(run._description_text(),
                         "The user's description of this project: Notes for the lab, kept weekly.")


if __name__ == "__main__":
    unittest.main()
