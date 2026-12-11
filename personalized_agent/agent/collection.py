"""THE COLLECTION: what the user found worth keeping stays, as it was said, until they take it out - as a to-do does.

Kept apart from the Newspaper it began in (the user, 2026-11-22: the Newspaper taken out, "add to collection要保留, 每个
message都可以add to collection, 侧边栏有个collections按钮"): anything the agent said can be kept - its words, its
link, why it was said - in `rec_collection`, the table it always had; taken out is kept as taken out, not erased.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def keep(db: Any, item_id: str, item: Dict[str, Any]) -> Dict[str, Any]:
    """Keep something said - once; a second time is the first."""
    from ..common.events.models import new_id
    item_id = str(item_id or "")
    if not item_id:
        raise ValueError("nothing to keep")
    kept = db.query_one("SELECT id FROM rec_collection WHERE story_id = ? AND removed_at = ''", (item_id,))
    if kept is not None:
        return {"ok": True, "id": kept["id"], "again": True}
    entry_id = new_id("reccol")
    db.execute("INSERT INTO rec_collection (id, collected_at, issue_id, story_id, story) VALUES (?, ?, '', ?, ?)",
               (entry_id, _now(), item_id, json.dumps(dict(item, recommended=True), ensure_ascii=False)))
    return {"ok": True, "id": entry_id}


def kept_item(db: Any, item_id: str) -> Optional[Dict[str, Any]]:
    """The collection's own copy of something kept, or None."""
    try:
        row = db.query_one("SELECT story FROM rec_collection WHERE story_id = ? ORDER BY collected_at DESC LIMIT 1",
                           (str(item_id),))
    except Exception:                        # no table yet
        return None
    if row is None:
        return None
    try:
        item = json.loads(row["story"] or "{}")
    except ValueError:
        return None
    return dict(item, id=str(item_id)) if isinstance(item, dict) else None


def take_out(db: Any, item_id: str) -> Dict[str, Any]:
    """Take something out of the collection. Kept as taken out, not erased."""
    db.execute("UPDATE rec_collection SET removed_at = ? WHERE story_id = ? AND removed_at = ''",
               (_now(), str(item_id)))
    return {"ok": True}


def items(db: Any) -> List[Dict[str, Any]]:
    """What is kept, the newest first - each as it was said (an old Newspaper story as it was printed)."""
    try:
        rows = db.query("SELECT id, collected_at, issue_id, story_id, story FROM rec_collection WHERE removed_at = '' "
                        "ORDER BY collected_at DESC")
    except Exception:                        # no table yet: nothing kept
        return []
    out = []
    for row in rows:
        try:
            item = json.loads(row["story"] or "{}")
        except ValueError:
            item = {}
        out.append({"id": row["id"], "collected_at": row["collected_at"], "issue_id": row["issue_id"],
                    "story_id": row["story_id"], "story": dict(item, id=row["story_id"])})
    return out


__all__ = ["keep", "kept_item", "take_out", "items"]
