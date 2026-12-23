"""THE REFLECTION (the user, 2026-12-20: "reflection按照C5版本替换"): once a day, the day just over read - its records
grouped and each group's scene written (the small model), and on a weekly day the last 30 days' too; the portrait of the
user written from them (weekly and daily: who they are first, then their mood, tastes, matters, people, guesses); a line
and a paragraph of each person the scenes name; and what the agent means to bring up with the user, kept as topics of
its chat notes. run.py says when and how; memory.py where it is kept, and the readers the chat, the glance and the
agent's chats call; graph.py the grouping; prompts.py the words of each call (the trials' own); people.py who a name is
and what is open with each person.

(The old 12-hour reflection - its lessons written into each step's md, its search shortening, its random wander - was
deleted 2026-12-20: "旧反思代码也删掉". A new work's cold start went to agent/work/cold_start.py, what the user did with
what they were told to common/reactions.py, what came of a chat the agent started to heartbeat/judgment/topic_outcomes.py.
Its calls' tokens are still counted under the module "reflection", common/modules.py TASK_MODULE.)
"""

from .memory import HEAD, ReflectionMemory
from .run import TASKS, Reflection

__all__ = ["Reflection", "ReflectionMemory", "TASKS", "HEAD"]
