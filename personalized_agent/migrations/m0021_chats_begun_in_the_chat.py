"""THE CHAT'S OWN CONVERSATIONS, MARKED AGAIN AS ITS OWN ALONE (the user, 2026-12-15: "这个聊天就和gpt的聊天一样，只认自己
里面发起的"): where the first marking (m0020) ran before it knew so, what it marked is looked at again by its rules
now - one begun before the chat had its own window is not the chat's, and one is judged by its first message alone (a
work handed from a chat says what it does in that chat, which stays the chat's). Where m0020 ran as it is now, nothing
changes.
"""

from __future__ import annotations

from typing import Any, Dict

from . import m0020_chats_made_by_the_chat as first

PHASE = "data"
SUMMARY = "The chat's own conversations marked again: only those begun in the chat's own window."


def run(ctx: Any) -> Dict[str, Any]:
    if not ctx.has_column("conversations", "made_by"):
        return {"chats": 0, "elsewhere": 0, "before": 0}
    before = ctx.db.query("SELECT id FROM conversations WHERE made_by = 'chat' AND created_at < ?", (first.CHAT_SINCE,))
    with ctx.db.write() as conn:
        conn.executemany("UPDATE conversations SET made_by = ? WHERE id = ?",
                         [(first.OTHER, str(row["id"])) for row in before])
        # Made since, and put elsewhere by the first marking: judged again by its rules now.
        conn.execute("UPDATE conversations SET made_by = NULL WHERE made_by = ? AND created_at >= ?",
                     (first.OTHER, first.CHAT_SINCE))
    said = first.run(ctx)
    return {**said, "before": len(before)}
