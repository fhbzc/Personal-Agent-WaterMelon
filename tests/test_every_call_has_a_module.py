"""EVERY MODEL CALL IS IN A MODULE (the user, 2026-11-22: "可以的" - about $280 of fourteen days' calls was under no
module, shown only by their own names): each task a call is made under, as the code names it, is counted in a
module - never as "task:<its name>". A new call with no module fails here, so it is given one when it is written."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import support  # noqa: F401

from personalized_agent.common.modules import UNNAMED, module_of

ROOT = Path(__file__).resolve().parents[1] / "personalized_agent"
#: `task="..."`, `task=f"..."` without a field, and `TASK... = "..."` - as the calls name their task.
NAMED = re.compile(r"""\btask\s*=\s*(?:f)?["']([^"'{}]{3,80})["']|\bTASK[A-Z_]*\s*(?::\s*str\s*)?=\s*["']([^"'{}]{3,80})["']""")
#: Tasks a call is given in another way (a positional argument, a name made of parts) - seen in the model call log.
ALSO = ("judge whether to brief", "brief the user", "know what the user waits for",
        "look for the answer the user waits for", "check a deadline's thing is done already",
        "heartbeat_notify_review", "heartbeat_notify_revise", "trigger_review", "trigger_revise",
        "project_round_review", "society_reply_review", "after_todo_review", "after_todo_revise", "after_todo_words",
        "own_work_done_review", "play_world_room:grown", "play_world_piece:new")


def named_tasks() -> dict:
    found = {}
    for path in ROOT.rglob("*.py"):
        for match in NAMED.finditer(path.read_text(encoding="utf-8", errors="ignore")):
            found.setdefault(match.group(1) or match.group(2), str(path.relative_to(ROOT)))
    return found


class EveryCallHasAModuleTests(unittest.TestCase):
    def test_every_task_the_code_names_is_in_a_module(self) -> None:
        found = named_tasks()
        self.assertGreater(len(found), 50, "the code's calls were found")
        missing = {task: where for task, where in found.items() if module_of(task).startswith(UNNAMED)}
        self.assertEqual(missing, {}, "give each of these a module in common/modules.py TASK_MODULE")

    def test_every_task_is_in_a_class_of_the_new_pipeline(self) -> None:
        """THE CLASSES (the user, 2026-11-22, the redesign's sections 39-40): each task the code names is counted in
        one of common/modules.py CLASSES - the old heartbeat's calls from before its steps were told apart aside."""
        from personalized_agent.common.modules import CLASSES
        classes = {one["key"] for one in CLASSES} | {"heartbeat (before modules)"}
        outside = {task: module_of(task) for task in list(named_tasks()) + list(ALSO)
                   if module_of(task) not in classes}
        self.assertEqual(outside, {})

    def test_the_calls_named_in_other_ways_too(self) -> None:
        self.assertEqual([task for task in ALSO if module_of(task).startswith(UNNAMED)], [])

    def test_a_review_or_a_rewrite_is_the_calls_own_module(self) -> None:
        self.assertEqual(module_of("heartbeat_notify_review"), module_of("heartbeat_notify"))
        self.assertEqual(module_of("after_todo_words"), module_of("after_todo"))
        self.assertTrue(module_of("nothing_like_this_review").startswith(UNNAMED), "only a call already named")


if __name__ == "__main__":
    unittest.main()
