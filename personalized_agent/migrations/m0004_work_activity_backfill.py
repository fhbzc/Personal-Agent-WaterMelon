"""WHAT THE WORK DID SINCE v4-LIGHT, INTO THE WORK PANEL (agent/work/activity.py `backfill`; the user, 2026-11-26: "这个算是
migration 代码的一部分"), once. Kept to its own mark (`BACKFILLED`): where it ran before the migrations were, nothing runs
again."""

from __future__ import annotations

from typing import Any, Dict

PHASE = "app"
SUMMARY = "Each work result decided since v4-light, an activity in the Work panel."


def run(ctx: Any) -> Dict[str, Any]:
    if ctx.app is None:
        return {"note": "no application here"}
    from ..agent.work.activity import backfill
    return {"activities": backfill(ctx.app)}
