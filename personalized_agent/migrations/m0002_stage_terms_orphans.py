"""THE TERMS OF STAGES THAT ARE GONE, LET GO OF (the user, 2026-11-28: "其它的都可以"): the experience was emptied and
its index of terms was not - ~130 000 rows of stages no longer kept."""

from __future__ import annotations

from typing import Any, Dict

PHASE = "data"
SUMMARY = "The stage terms of no stage kept, deleted."


def run(ctx: Any) -> Dict[str, Any]:
    if not ctx.has_table("stage_terms"):
        return {"terms": 0}
    if not ctx.has_table("experience_stages"):
        with ctx.db.write() as conn:
            cursor = conn.execute("DELETE FROM stage_terms")
        return {"terms": cursor.rowcount}
    with ctx.db.write() as conn:
        cursor = conn.execute("DELETE FROM stage_terms WHERE stage_id NOT IN (SELECT id FROM experience_stages)")
    return {"terms": cursor.rowcount}
