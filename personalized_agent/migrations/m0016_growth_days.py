"""THE GROWTH'S OWN TABLE (the user, 2026-12-03: "属性值每天评价一次，可以的"): each day the agent evaluated - its words, the
attributes' deltas and why, the bases as they were then - and the day the call was made, so it is made at most once a
day (agent/growth.py).

Only the table is made here; the first evaluation comes after a heartbeat on the next day at the computer. Run again,
the table is there: nothing changes.
"""

from __future__ import annotations

from typing import Any, Dict

PHASE = "data"
SUMMARY = "The growth's table, for each day the agent evaluated and its attributes' deltas."


def run(ctx: Any) -> Dict[str, Any]:
    from ..agent.growth import SCHEMA
    there = ctx.has_table("growth_days")
    if not there:
        with ctx.db.write() as conn:
            conn.executescript(SCHEMA)
    return {"made": not there}
