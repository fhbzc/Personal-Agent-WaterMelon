"""WHAT THE AGENT SAID IN THE SIDE PANEL AND THE USER HAS NOT READ YET (the user, 2026-12-03: "如果历史消息我还没看过，是可以
保留蓝点。但是你现在对什么算已读的判断好像有问题"; chose "滚到眼前，加一个兜底是鼠标点一下。另外所有unread的消息要有特殊标识，
很容易看出来（历史记录就算全部read了，从现在开始算)").

Read is kept here, by message, never guessed by the page: a message of the agent's - an answer in the Chat, a card in
Notifications - is unread from the moment it is said until the side panel says it was read (scrolled into view and
stayed there a moment, or pressed). Everything said before this was first looked at counts as read (`since`: the first
look, kept as the row SINCE). The page marks each unread one and puts the dot on a view's tab while it has any.

What counts: the agent's own words (role "assistant", some words) - not the application's lines in the user's place, not
the summary marks, not the screen's steps, not a notification's answer kept for the model.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS side_reads (
    message_id TEXT PRIMARY KEY,
    read_at    TEXT NOT NULL
);
"""
#: The row that keeps from when unread is counted: everything said before it is read.
SINCE = "*since*"
#: Said by the application, or marks: never unread.
NOT_SAID = {"notification_answer", "compacted", "work_handover", "screen_approved", "command_approved", "browser_approved"}


def _now(now: Optional[datetime] = None) -> str:
    return (now or datetime.now(timezone.utc)).isoformat()


def ensure(db: Any) -> None:
    with db.write() as conn:
        conn.executescript(SCHEMA)


def since(db: Any, now: Optional[datetime] = None) -> str:
    """From when unread is counted - the first look, kept."""
    ensure(db)
    rows = db.query("SELECT read_at FROM side_reads WHERE message_id = ?", (SINCE,))
    if rows:
        return str(rows[0]["read_at"])
    stamp = _now(now)
    with db.write() as conn:
        conn.execute("INSERT OR IGNORE INTO side_reads (message_id, read_at) VALUES (?, ?)", (SINCE, stamp))
    rows = db.query("SELECT read_at FROM side_reads WHERE message_id = ?", (SINCE,))
    return str(rows[0]["read_at"]) if rows else stamp


def _meta(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        found = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def counts_as_said(role: str, content: str, metadata: Any) -> bool:
    """The agent's own words to the user - what can be unread."""
    meta = _meta(metadata)
    return (role == "assistant" and bool(str(content or "").strip())
            and str(meta.get("origin") or "") not in NOT_SAID and meta.get("kind") != "screen_control")


def unread(db: Any, chat: str, notes: str) -> Dict[str, Any]:
    """Those not read yet: {"chat": [message ids], "notes": [message ids], "note_ids": [their notifications' ids]}."""
    start = since(db)
    out: Dict[str, Any] = {"chat": [], "notes": [], "note_ids": []}
    views = {ident: view for ident, view in ((chat, "chat"), (notes, "notes")) if ident}
    if not views:
        return out
    marks = ",".join("?" * len(views))
    rows = db.query(f"SELECT id, conversation_id, role, content, metadata FROM messages WHERE conversation_id IN ({marks}) "
                    "AND created_at > ? AND role = 'assistant' AND id NOT IN (SELECT message_id FROM side_reads) "
                    "ORDER BY created_at", (*views, start))
    for row in rows:
        if not counts_as_said(row["role"], row["content"], row["metadata"]):
            continue
        view = views.get(str(row["conversation_id"]))
        if not view:
            continue
        out[view].append(str(row["id"]))
        note = str(_meta(row["metadata"]).get("notification_id") or "")
        if view == "notes" and note:
            out["note_ids"].append(note)
    return out


def said_after(db: Any, chat: str, notes: str, after: str) -> bool:
    """NEW SINCE THE PANEL WAS PUT AWAY (the user, 2026-12-23: "现在这个蓝点，好像没新消息呀"; "打开一次侧边面板之后蓝点就灭";
    "注意notification和chat两个面板都是的"): whether the agent said anything unread in either view - an answer in the Chat,
    a card in Notifications - after `after` (UTC, ISO). The dot on the panel's tab at the screen's edge."""
    views = [ident for ident in (chat, notes) if ident]
    if not views or not after:
        return False
    marks = ",".join("?" * len(views))
    rows = db.query(f"SELECT role, content, metadata FROM messages WHERE conversation_id IN ({marks}) AND created_at > ? "
                    "AND role = 'assistant' AND id NOT IN (SELECT message_id FROM side_reads) ORDER BY created_at",
                    (*views, max(str(after), since(db))))
    return any(counts_as_said(row["role"], row["content"], row["metadata"]) for row in rows)


def mark(db: Any, ids: Iterable[str] = (), notes: Iterable[str] = (), notes_conversation: str = "",
         now: Optional[datetime] = None) -> int:
    """Read: these messages - and the messages of these notifications (a card known by its notification)."""
    wanted = {str(one) for one in ids if one and str(one) != SINCE}
    notes = [str(one) for one in notes if one]
    if notes and notes_conversation:
        for row in db.query("SELECT id, metadata FROM messages WHERE conversation_id = ? AND role = 'assistant' "
                            "AND created_at > ?", (notes_conversation, since(db))):
            if str(_meta(row["metadata"]).get("notification_id") or "") in notes:
                wanted.add(str(row["id"]))
    if not wanted:
        return 0
    ensure(db)
    stamp = _now(now)
    with db.write() as conn:
        before = conn.total_changes
        conn.executemany("INSERT OR IGNORE INTO side_reads (message_id, read_at) VALUES (?, ?)",
                         [(one, stamp) for one in sorted(wanted)])
        return int(conn.total_changes - before)


__all__ = ["SCHEMA", "since", "unread", "said_after", "mark", "counts_as_said", "ensure"]
