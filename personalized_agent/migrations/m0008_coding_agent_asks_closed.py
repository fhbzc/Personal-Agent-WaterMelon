"""WHAT THE USER'S OWN CODING AGENT ASKED OR TOLD THEM, CLOSED ONCE (the user, 2026-11-28: "the remaining ~10 old things that
are Claude Code's decisions and requests also be closed? 可以").

The rule (heartbeat.py, 47c0c94): a coding agent the user directs is their own tool - what it asks them ("decide whether
Claude Code ..."), tells them to do ("Tell Claude Code which ...", "Answer Claude Code's open points") or is to build is
their own work going on, never an item. The things made of those before the rule are closed, as m0007 closed the
waits on one: each open or waiting thing seen on the screen whose title OR TYPE names a coding agent (the user,
2026-11-29: "Do the timezone unification yourself ..." - typed "coding agent implementation", its title naming none -
was asked about as overdue; "扩大 m0008 的判断条件"; m0009 runs it again where it ran before).
"""

from __future__ import annotations

from typing import Any, Dict, List

from .m0007_coding_agent_waits_closed import CODING_AGENTS, close

PHASE = "app"
SUMMARY = "The open things that were the user's coding agent's questions or asks closed, with any question still open."

WHY = ("What the user's own coding agent asked or told them, or was to build - their own work going on with their own "
       "tool, not a matter for the agent (closed once, when the rule came in).")


def run(ctx: Any) -> Dict[str, Any]:
    if getattr(ctx.app, "things", None) is None:
        return {"closed": 0, "note": "no things here"}
    idents: List[str] = [str(row["id"]) for row in ctx.db.query(
        "SELECT id, title, type FROM things WHERE status IN ('open', 'waiting') AND source = 'screen'")
        if CODING_AGENTS.search(str(row["title"] or "")) or CODING_AGENTS.search(str(row["type"] or ""))]
    return close(ctx, idents, WHY, "Not needed: it was your own coding agent's to ask")
