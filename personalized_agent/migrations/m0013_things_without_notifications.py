"""THE THINGS KEPT BEFORE THE WORK STEP SET NOTIFICATIONS, PUT TO IT ONCE (the user, 2026-12-03: "可以加" - a thing going on
with a deadline and no notification was never judged for one: the work step could set none before, and the old
notifications step that did is no longer run).

Each thing going on whose deadline is still ahead and which has no notification still to come is WOKEN, once, its why
saying so (`WHY`): the work step's next round sets its notifications, or none - after that, none set is its word.
Its status is left as it is. Run again, it finds them woken or judged and changes nothing.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict

PHASE = "data"
SUMMARY = "The things with a deadline ahead and no notification, put once to the work step to set theirs."

#: A thing woken by this: its woken_why begins so.
WHY = ("No notification set yet: it was kept before the work step set notifications. Set its notifications by its "
       "deadline and timing if it needs any (\"notify\"), else none; keep its status as it is unless something changed.")
#: In the migrations' own record: the things woken, so a thing is never woken twice by it.
DONE_KEY = "notify_review_woken"


def _ahead(due: str, now: datetime) -> bool:
    text = str(due or "").strip()
    if len(text) == 10:
        return text >= now.astimezone().date().isoformat()
    try:
        at = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return False                                     # words, not a date: not known to be ahead
    return (at if at.tzinfo else at.astimezone()) > now


def run(ctx: Any) -> Dict[str, Any]:
    if not ctx.has_table("things") or not ctx.has_table("scheduled_tasks"):
        return {"woken": 0}
    now = datetime.now(timezone.utc)
    woken = []
    with ctx.db.write() as conn:
        rows = conn.execute("SELECT id, due, woken_why FROM things WHERE status IN ('open', 'waiting', 'working') "
                            "AND due != ''").fetchall()
        for ident, due, woken_why in rows:
            if not _ahead(due, now) or str(woken_why or "").startswith(WHY[:30]):
                continue
            has = conn.execute("SELECT 1 FROM scheduled_tasks WHERE status = 'pending' "
                               "AND json_extract(metadata, '$.thing') = ? LIMIT 1", (ident,)).fetchone()
            if has:
                continue
            conn.execute("UPDATE things SET woken_at = ?, woken_why = ? WHERE id = ?", (now.isoformat(), WHY, ident))
            woken.append(ident)
    return {"woken": len(woken), DONE_KEY: json.loads(json.dumps(woken))}
