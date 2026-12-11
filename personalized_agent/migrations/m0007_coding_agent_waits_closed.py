"""THE WAITS ON THE USER'S OWN CODING AGENT, CLOSED ONCE (the user, 2026-11-28: "Clean up the old open things that wait
on a coding agent, once ... 可以的").

A coding agent the user directs (Claude Code, Codex, Cursor, Copilot and the like) is their own tool, never someone the
agent waits on (heartbeat.py, 47c0c94) - but the things made before that rule wait on one still: the waiting check
looks for its results, reminds the user of a deadline nobody set, and at last asks them (a cache check done the day
before, asked about as missing). Each open or waiting thing whose wait is FROM a coding agent is closed, said why in
its log, and a question still open about it is let go (done already: the user's own work).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List

PHASE = "app"
SUMMARY = "The open things waiting on the user's own coding agent closed, with any question still open about them."

#: The coding agents, by the names their sessions go by.
CODING_AGENTS = re.compile(r"claude[ -]?code|\bcodex\b|\bcursor\b|copilot|windsurf|\baider\b|gemini cli|coding agent",
                           re.I)
WHY = ("Waited on the user's own coding agent - their own tool, not someone to wait on: what it does is their own work "
       "going on (closed once, when the rule came in).")


def close(ctx: Any, idents: List[str], why: str, said: str) -> Dict[str, Any]:
    """EACH THING CLOSED, SAID WHY IN ITS LOG, AND A QUESTION STILL OPEN ABOUT IT LET GO - done already, its card (read or
    not) saying `said` with no buttons. (m0008 the same.)"""
    app = ctx.app
    closed: List[str] = [ident for ident in idents if app.things.close(ident, why, by="a migration") is not None]
    questions = 0
    for ident in closed:
        for held in ctx.db.query("SELECT id FROM approvals_held WHERE status = 'open' AND kind = 'work_question' "
                                 "AND payload LIKE ?", (f"%{ident}%",)):
            ctx.db.execute("UPDATE approvals_held SET status = 'done_already', decided_at = ?, why = why || ? "
                           "WHERE id = ? AND status = 'open'",
                           (datetime.now(timezone.utc).isoformat(), "\nLet go by the agent: " + why, held["id"]))
            try:
                # Its cards, read or not (`_question_cards` gives the unread alone; a card seen still has its buttons).
                cards = [card for card in (app.notifications.get(str(one["id"])) for one in ctx.db.query(
                    "SELECT id FROM notifications WHERE dedupe_key = ?", (f"work-question:{held['id']}",))) if card]
                app._fold_cards(cards, {"answered_elsewhere": {"answer": "Not needed", "on": "", "said": said}})
            except Exception:
                ctx.notes.append(f"the card of {held['id']} could not be marked")
            questions += 1
    return {"closed": len(closed), "questions_let_go": questions, "things": closed}


def run(ctx: Any) -> Dict[str, Any]:
    if getattr(ctx.app, "things", None) is None or not ctx.has_column("things", "waiting"):
        return {"closed": 0, "note": "no things here"}
    idents: List[str] = []
    for row in ctx.db.query("SELECT id, waiting FROM things WHERE status IN ('open', 'waiting')"):
        try:
            waits = json.loads(row["waiting"] or "{}")
        except ValueError:
            continue
        if isinstance(waits, dict) and CODING_AGENTS.search(str(waits.get("from") or "")):
            idents.append(str(row["id"]))
    return close(ctx, idents, WHY, "Not needed: it waited on your own coding agent")
