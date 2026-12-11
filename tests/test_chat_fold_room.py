"""Through Claude Code the chat's window is smaller (2026-11-22): a fold must leave room for the summary and for what
is said next - not fold again before every answer (a side agent's note: folded to 64,000 of 80,000, a long summary
filled the rest at once). Everything here is made up."""

from __future__ import annotations

import unittest

import support  # noqa: F401

from personalized_agent.agent.core import agent_core


class _Kept:
    """A conversation's summary, as the store keeps it."""

    def __init__(self) -> None:
        self.row = None

    def summary(self, _conversation_id):
        return self.row

    def save_summary(self, conversation_id, through_id, covered, summary):
        self.row = {"conversation_id": conversation_id, "through_id": through_id, "covered": covered,
                    "summary": summary}
        return self.row


def _turns(start: int, count: int, size: int = 2000):
    return [{"id": f"m{n}", "role": "user" if n % 2 == 0 else "assistant", "content": f"{n} " + "x" * size}
            for n in range(start, start + count)]


class FoldRoomTests(unittest.TestCase):
    def setUp(self) -> None:
        self.was = agent_core.WINDOW_FOR
        agent_core.WINDOW_FOR = lambda: (agent_core.CLI_HISTORY_BUDGET_CHARS, agent_core.CLI_RECENT_BUDGET_CHARS)
        self.addCleanup(setattr, agent_core, "WINDOW_FOR", self.was)

    def test_a_long_summary_still_leaves_room_before_the_next_fold(self) -> None:
        kept, asked = _Kept(), []
        longest = "S" * 20_000                                  # ~5,000 tokens: the summary's most

        def summarise(prior, older, task_id, debug):
            asked.append(len(older))
            return longest, ""

        turns = _turns(0, 60)                                  # ~120,000 characters: past the 80,000 window
        folded = agent_core.fold(kept, "c1", turns, summarise, "t")
        self.assertEqual(len(asked), 1)
        self.assertGreater(folded["folded"], 0)
        # Then, message by message, about 16,000 characters more: no fold before each answer.
        for more in range(8):
            turns = turns + _turns(60 + more, 1)
            self.assertFalse(agent_core.fold_due(kept, "c1", turns), f"folded again after {more + 1} more")
        self.assertEqual(len(asked), 1)

    def test_the_window_through_claude_code_and_its_fold_leave_the_summary_room(self) -> None:
        room = agent_core.CLI_HISTORY_BUDGET_CHARS - agent_core.CLI_RECENT_BUDGET_CHARS
        self.assertGreaterEqual(room, 20_000 + 15_000, "the summary's most and a few turns more")
        self.assertGreaterEqual(agent_core.HISTORY_BUDGET_CHARS - agent_core.RECENT_BUDGET_CHARS, 20_000)


if __name__ == "__main__":
    unittest.main()
