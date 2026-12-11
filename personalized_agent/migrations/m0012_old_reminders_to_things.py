"""THE OLD NOTIFICATIONS STEP'S REMINDERS STILL TO COME, EACH PUT TO ITS THING OR CLOSED (the user, 2026-12-03: "你看看现在
所有的旧提醒，有个migration stage, 能arrange到事情的connect上，不能的直接关掉。做个一次性的migration其它user也会有").

The heartbeat's notifications step is not run any more (agent/things/notices.py): what it set and is still to come had
nothing left to close it - a thing closed, its reminder still told. Each is MARKED here, once, to be arranged
(`TO_ARRANGE` in its metadata); the WORK STEP's next round is given them, with the things closest to each, and says of
each: the thing it is of (one going on, or a new one - a visit kept apart from the decision about it), or none - closed,
with why (agent/things/work_step.py `_arrange_old`). Until then each is told at its time as before.

Run again, it finds them marked and changes nothing; one the work step has arranged is not marked again.
"""

from __future__ import annotations

import json
from typing import Any, Dict

PHASE = "data"
SUMMARY = "The old notifications step's reminders still to come, marked for the work step to put to a thing or close."

#: In a reminder's metadata: it is to be put to its thing, or closed, by the work step.
TO_ARRANGE = "to_arrange"


def run(ctx: Any) -> Dict[str, Any]:
    if not ctx.has_table("scheduled_tasks"):
        return {"marked": 0}
    marked = 0
    with ctx.db.write() as conn:
        for row in conn.execute("SELECT id, metadata FROM scheduled_tasks WHERE status = 'pending' "
                                "AND execution_type = 'notification' AND created_by = 'heartbeat'").fetchall():
            try:
                metadata = json.loads(row[1] or "{}")
            except ValueError:
                metadata = {}
            if not isinstance(metadata, dict) or TO_ARRANGE in metadata or metadata.get("thing"):
                continue
            metadata[TO_ARRANGE] = True
            conn.execute("UPDATE scheduled_tasks SET metadata = ? WHERE id = ?",
                         (json.dumps(metadata, ensure_ascii=False), row[0]))
            marked += 1
    return {"marked": marked}
