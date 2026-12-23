"""WHAT CAME OF THE CHATS THE AGENT STARTED (the user, 2026-12-14: "小模型的.md是不是也要有相关话题").

The topics themselves are files of the agent's chat notes (heartbeat/judgment/chat_notes.py, kind "topic" - the user,
2026-12-15: the large model keeps its own notes, as the chat keeps its memory), each with when it suits and until when;
one talked of is marked so by code (`ChatNotes.talked`), and what came of it is written on it here (the minute's look, look.py `chat_outcomes`).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

#: A chat it started: what the user said back within so long counts as its answer; looked at once so long has passed.
REPLY_MINUTES, OUTCOME_AFTER_MINUTES = 90, 120


def reply_of(messages: List[Dict[str, Any]], opened_at: datetime) -> str:
    """WHAT THE USER SAID BACK to a chat the agent started: their messages within REPLY_MINUTES after it, counted."""
    until = opened_at + timedelta(minutes=REPLY_MINUTES)
    said = []
    for one in messages:
        if one.get("role") != "user":
            continue
        try:
            at = datetime.fromisoformat(str(one.get("created_at") or "").replace("Z", "+00:00"))
        except ValueError:
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=timezone.utc)
        if opened_at < at <= until:
            said.append(at)
    if not said:
        return "no answer"
    minutes = max(1, int((said[-1] - opened_at).total_seconds() // 60))
    return f"{len(said)} message{'s' if len(said) != 1 else ''} in {minutes} min"


def fill_outcomes(notes: Any, started: List[Dict[str, Any]], messages_of: Callable[[datetime], List[Dict[str, Any]]],
                  now: Optional[datetime] = None) -> int:
    """WHAT CAME OF EACH CHAT IT STARTED, once OUTCOME_AFTER_MINUTES have passed: kept on it ("outcome") - and, one about a
    topic, written on that topic's note (`notes`: the chat notes, heartbeat/judgment/chat_notes.py). How many notes were
    written."""
    now = now or datetime.now(timezone.utc)
    made = 0
    for one in started:
        topic = str(one.get("topic") or "")
        try:
            at = datetime.fromisoformat(str(one.get("at") or ""))
        except ValueError:
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=timezone.utc)
        if one.get("outcome") or now - at < timedelta(minutes=OUTCOME_AFTER_MINUTES):
            continue
        outcome = reply_of(messages_of(at), at)
        one["outcome"] = outcome
        if topic and notes.outcome(topic, outcome):
            made += 1
    return made


__all__ = ["reply_of", "fill_outcomes", "REPLY_MINUTES", "OUTCOME_AFTER_MINUTES"]
