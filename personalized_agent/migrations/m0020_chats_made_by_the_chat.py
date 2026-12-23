"""THE CHAT'S OWN CONVERSATIONS, MARKED (the user, 2026-12-15: "包括这种，都不会留在chat里,chat里只认chat创建的会话"): its
list shows those made by the chat alone (conversations.made_by "chat", agent/dialog/store.py) - marked as they are
made from now on; the earlier ones here, once. As a chat of GPT's, only those begun in it (the user: "这个聊天就和gpt的
聊天一样，只认自己里面发起的"): one made by the chat is one made since the chat had its own window (CHAT_SINCE) that is
none of:
- the side panel's own chat or its notifications (their ids in the settings);
- a reply to one message (a message's "thread");
- an event's or one of its things' (report_events, report_event_items);
- a work's, a notification's or an event's, by what its FIRST message says it came from ("origin") - a work handed from
  a chat says what it does in that chat, which stays the chat's.
Run again, only conversations not marked yet are looked at - every one is marked either way.
"""

from __future__ import annotations

import json
from typing import Any, Dict, Set

PHASE = "data"
SUMMARY = "The chat's own conversations marked as its, so that its list shows them alone."

#: What a message says it came from, in a conversation not made by the chat.
ELSEWHERE = ("chat_work", "notification", "notification_answer", "report_event")
#: A conversation looked at and made elsewhere: marked so, never looked at again.
OTHER = "other"
#: When the chat had a window of its own (ui/desktop.py chat_pop, 2026-12-06): one made before was the main window's
#: Chat tab's or the bubble's - not begun in this chat.
CHAT_SINCE = "2026-12-06"


def _loads(text: Any) -> Dict[str, Any]:
    try:
        found = json.loads(text or "{}")
    except (TypeError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def run(ctx: Any) -> Dict[str, Any]:
    if not ctx.has_column("conversations", "made_by"):
        return {"chats": 0, "elsewhere": 0}
    elsewhere: Set[str] = set()
    if ctx.config is not None:
        for key in ("side_conversation_id", "side_notes_conversation_id"):
            elsewhere.add(str(ctx.config.get(key, "") or ""))
    for row in ctx.db.query("SELECT metadata FROM messages WHERE metadata LIKE '%\"thread\"%'"):
        said = _loads(row.get("metadata"))
        if said.get("thread"):
            elsewhere.add(str(said["thread"]))
    # By its first message alone: what it was begun as.
    for row in ctx.db.query("SELECT m.conversation_id, m.metadata FROM messages m WHERE m.rowid = (SELECT m2.rowid "
                            "FROM messages m2 WHERE m2.conversation_id = m.conversation_id "
                            "ORDER BY m2.created_at, m2.rowid LIMIT 1)"):
        if _loads(row.get("metadata")).get("origin") in ELSEWHERE:
            elsewhere.add(str(row.get("conversation_id") or ""))
    for table in ("report_events", "report_event_items"):
        if ctx.has_column(table, "conversation_id"):
            elsewhere.update(str(row["conversation_id"]) for row in ctx.db.query(
                f"SELECT conversation_id FROM {table} WHERE conversation_id IS NOT NULL AND conversation_id != ''"))
    elsewhere.discard("")
    unmarked = []
    for row in ctx.db.query("SELECT id, created_at FROM conversations WHERE made_by IS NULL"):
        unmarked.append(str(row["id"]))
        if str(row.get("created_at") or "") < CHAT_SINCE:
            elsewhere.add(str(row["id"]))                # begun before the chat had its window
    chats = [one for one in unmarked if one not in elsewhere]
    others = [one for one in unmarked if one in elsewhere]
    with ctx.db.write() as conn:
        conn.executemany("UPDATE conversations SET made_by = 'chat' WHERE id = ?", [(one,) for one in chats])
        conn.executemany("UPDATE conversations SET made_by = ? WHERE id = ?", [(OTHER, one) for one in others])
    return {"chats": len(chats), "elsewhere": len(others)}
