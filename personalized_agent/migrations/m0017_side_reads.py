"""WHAT THE USER HAS READ IN THE SIDE PANEL (agent/side_reads.py; the user, 2026-12-03: "历史记录就算全部read了，从现在开始
算"): its table made, and from when unread is counted kept as now - everything said before it read.

Run again, the table and its start are there: nothing changes.
"""

from __future__ import annotations

from typing import Any, Dict

PHASE = "data"
SUMMARY = "What the side panel has shown read, everything said before now counted as read."


def run(ctx: Any) -> Dict[str, Any]:
    from ..agent.side_reads import since
    there = ctx.has_table("side_reads")
    return {"made": not there, "since": since(ctx.db)}
