"""EVERY DUE KEPT AS EVERY DUE IS NOW (scheduler/core/given.py `due_given`; the user, 2026-11-28: the deadlines too).

A due a model wrote with the user's offset ("2026-11-28T17:00:00-06:00"), or a held approval's time kept as the
wall's ("2026-12-01 09:30", this computer's clock), turned to its moment in UTC; a date alone stays a date, and words
that tell no date ("later today", "about 2026-11-27T13:03-06:00") are kept as words - counted, not read.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Tuple

from ..scheduler.core.given import due_given

PHASE = "data"
SUMMARY = "Every due (items, things, held approvals, a wait's until) with a time turned to UTC; dates and words kept."

COLUMNS: Tuple[Tuple[str, str], ...] = (("state_items", "due"), ("things", "due"), ("approvals_held", "due"))


def run(ctx: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    with ctx.db.write() as conn:
        for table, column in COLUMNS:
            if not ctx.has_column(table, column):
                continue
            counts = {"turned": 0, "kept": 0}
            changes: List[Tuple[str, int]] = []
            for row in conn.execute(f"SELECT rowid AS n, {column} AS v FROM {table} WHERE {column} IS NOT NULL "
                                    f"AND {column} != ''").fetchall():
                kept, _note = due_given(row["v"])
                if kept != row["v"]:
                    changes.append((kept, row["n"]))
                    counts["turned"] += 1
                else:
                    counts["kept"] += 1
            conn.executemany(f"UPDATE {table} SET {column} = ? WHERE rowid = ?", changes)
            out[f"{table}.{column}"] = counts
        # A thing's wait: its `until` the same.
        if ctx.has_column("things", "waiting"):
            changes = []
            for row in conn.execute("SELECT rowid AS n, waiting FROM things WHERE waiting LIKE '%until%'").fetchall():
                try:
                    waits = json.loads(row["waiting"] or "{}")
                except ValueError:
                    continue
                if not isinstance(waits, dict) or not waits.get("until"):
                    continue
                kept, _note = due_given(waits["until"])
                if kept != waits["until"]:
                    changes.append((json.dumps(dict(waits, until=kept), ensure_ascii=False), row["n"]))
            conn.executemany("UPDATE things SET waiting = ? WHERE rowid = ?", changes)
            out["things.waiting.until"] = {"turned": len(changes)}
    return out
