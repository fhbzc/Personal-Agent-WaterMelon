"""THE EVENTS' OWN TIMES, PUT BESIDE THEIR REMINDERS (the user, 2026-12-11: the calendar showed a meeting at its
reminder's time). A notification made before its event's time was kept on it (scheduler/core/event_times.py) is given it
from its thing's timing - a start known, its end only if the thing has one: nothing is guessed for what was there before
("不需要了"). Only those still to come; run again, it finds them done and changes nothing.
"""

from __future__ import annotations

import json
from typing import Any, Dict

PHASE = "data"
SUMMARY = "Each event still to come shown at its own time on the calendar, beside its reminder's."


def run(ctx: Any) -> Dict[str, Any]:
    if not ctx.has_table("things") or not ctx.has_table("scheduled_tasks"):
        return {"given": 0}
    from ..common.events.models import parse_iso
    from ..scheduler.core.event_times import EVENT, from_timing
    given = 0
    with ctx.db.write() as conn:
        rows = conn.execute(
            "SELECT s.id, s.scheduled_at, s.recurrence, s.metadata, t.timing FROM scheduled_tasks s JOIN things t "
            "ON t.id = json_extract(s.metadata, '$.thing') WHERE s.status IN ('pending', 'disabled') "
            "AND json_extract(s.metadata, '$.purpose') = 'event_start'").fetchall()
        for ident, at, rule, kept, timing in rows:
            metadata = json.loads(kept or "{}")
            if metadata.get(EVENT):
                continue
            event = from_timing(json.loads(timing or "{}"), parse_iso(at), json.loads(rule or "{}"))
            if not event:
                continue
            metadata[EVENT] = event
            conn.execute("UPDATE scheduled_tasks SET metadata = ? WHERE id = ?",
                         (json.dumps(metadata, ensure_ascii=False), ident))
            given += 1
    return {"given": given}
