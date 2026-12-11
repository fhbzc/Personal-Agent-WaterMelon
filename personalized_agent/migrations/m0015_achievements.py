"""THE ACHIEVEMENTS' OWN TABLE (the user, 2026-12-03: "再加一个panel，是成就系统"): each achievement met - when, what showed
it, whether it was found already met ("backfilled"), when its popup was shown (agent/achievements.py).

Only the table is made here; what is already met is found by the achievements' first look, as the application starts
- kept as found already met, one summary popup at most, never one each. Run again, the table is there: nothing changes.
"""

from __future__ import annotations

from typing import Any, Dict

PHASE = "data"
SUMMARY = "The achievements' table, for what is met and when its popup was shown."


def run(ctx: Any) -> Dict[str, Any]:
    from ..agent.achievements import SCHEMA
    there = ctx.has_table("achievements")
    if not there:
        with ctx.db.write() as conn:
            conn.executescript(SCHEMA)
    return {"made": not there}
