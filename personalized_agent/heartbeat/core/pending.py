"""WAITING FOR A TIME: what the user agreed to whose time is not known yet - "the
time works for me" about a talk, when the message with the time is folded
away; a meeting both said yes to, its day still to be set.

The user can take one off, or reword it, on the Calendar. (The heartbeat's
notifications step that wrote, resolved and dropped them, and the triggers
that ran it at once, were deleted - the user, 2026-12-15: "step_notify的代码
你也可以检查一下，应该也是不用的，可以删了"; what was kept stays.)
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class PendingStore:
    """The things waiting for a time."""

    def __init__(self, db: Any) -> None:
        self.db = db

    def add(self, title: str, detail: str = "", people: Optional[List[str]] = None,
            evidence: Optional[List[str]] = None, by: str = "agent") -> Optional[str]:
        from ...common.events.models import new_id
        title = " ".join(str(title or "").split())          # as written (2026-12-02: no cuts)
        if not title:
            return None
        # Not twice: one open with the same words is the same thing.
        for one in self.open():
            if one["title"].casefold() == title.casefold():
                return None
        ident = new_id("wait")
        self.db.execute(
            "INSERT INTO pending_confirmations (id, title, detail, people, evidence, status, "
            "by, created_at, updated_at, closed_why, task_id) VALUES (?, ?, ?, ?, ?, 'open', ?, "
            "?, ?, '', '')",
            (ident, title, str(detail or ""),
             json.dumps([str(p) for p in people or []], ensure_ascii=False),
             json.dumps([str(e) for e in evidence or []]), by, _now(), _now()))
        return ident

    def close(self, ident: str, status: str, why: str = "", task_id: str = "") -> bool:
        if status not in ("resolved", "dropped"):
            raise ValueError("resolved or dropped")
        row = self.db.query_one("SELECT status FROM pending_confirmations WHERE id = ?",
                                (str(ident),))
        if row is None or row["status"] != "open":
            return False
        self.db.execute("UPDATE pending_confirmations SET status = ?, closed_why = ?, task_id = ?, "
                        "updated_at = ? WHERE id = ?",
                        (status, str(why or ""), str(task_id or ""), _now(), str(ident)))
        return True

    def edit(self, ident: str, title: str = "", detail: Optional[str] = None) -> bool:
        row = self.db.query_one("SELECT * FROM pending_confirmations WHERE id = ?", (str(ident),))
        if row is None:
            return False
        self.db.execute("UPDATE pending_confirmations SET title = ?, detail = ?, updated_at = ? "
                        "WHERE id = ?",
                        ((title or row["title"]),
                         row["detail"] if detail is None else str(detail), _now(),
                         str(ident)))
        return True

    def open(self) -> List[Dict[str, Any]]:
        return [self._shaped(row) for row in self.db.query(
            "SELECT * FROM pending_confirmations WHERE status = 'open' ORDER BY created_at")]

    def recent(self, most: int = 50) -> List[Dict[str, Any]]:
        return [self._shaped(row) for row in self.db.query(
            "SELECT * FROM pending_confirmations ORDER BY updated_at DESC LIMIT ?", (int(most),))]

    @staticmethod
    def _shaped(row: Any) -> Dict[str, Any]:
        one = dict(row)
        for key in ("people", "evidence"):
            try:
                one[key] = json.loads(one.get(key) or "[]")
            except ValueError:
                one[key] = []
        return one


__all__ = ["PendingStore"]
