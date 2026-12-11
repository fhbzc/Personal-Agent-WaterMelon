"""THE TO-DO LIST, TAKEN OFF (the user, 2026-11-28: "这些待办都可以删掉，也不用检查了，之后也不会增加了"): every to-do not
deleted yet, marked deleted - kept in its table, read by nothing."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict

PHASE = "data"
SUMMARY = "Every to-do marked deleted: the to-do list went."


def run(ctx: Any) -> Dict[str, Any]:
    if not ctx.has_table("todo_items"):
        return {"todos": 0, "note": "no to-do list here"}
    with ctx.db.write() as conn:
        cursor = conn.execute("UPDATE todo_items SET deleted_at = ? WHERE deleted_at = ''",
                              (datetime.now(timezone.utc).isoformat(),))
    return {"todos": cursor.rowcount}
