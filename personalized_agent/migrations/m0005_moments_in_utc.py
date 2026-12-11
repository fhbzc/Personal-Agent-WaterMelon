"""EVERY MOMENT KEPT IN UTC (the user, 2026-11-28: "所以现在的情况，migration怎么办，怎么处理之前的时间"; common/times.py).

The moments a model wrote with the user's offset ("2026-11-26T12:24:20-06:00") were kept so, beside moments kept in
UTC - and compared as text, six hours wrong. Each is turned to UTC: nothing is lost, its offset said exactly which
moment it was (and a state keeps what the user's wall said in its metadata's `local`). What is already UTC is let be;
a date alone stays a date; a time with no offset, or text that is no time, is left as it was and counted.
"""

from __future__ import annotations

import json
import re
from datetime import timezone
from typing import Any, Dict, List, Tuple

from ..common.times import is_utc_text, parse

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_OFFSET = re.compile(r"[+-]\d{2}:?\d{2}$")

PHASE = "data"
SUMMARY = "Every moment kept with an offset (states, items, people's matters, writing and activity) turned to UTC."

#: (table, column) - each a moment.
COLUMNS: Tuple[Tuple[str, str], ...] = (
    ("states", "starts_at"), ("states", "ends_at"), ("state_items", "seen_at"), ("person_matters", "at"),
    ("connection_writing", "at"), ("connection_activity", "at"))


def _turned(value: Any) -> Tuple[Any, str]:
    """(the value to keep, what was done: "utc" | "turned" | "date" | "left")."""
    text = str(value or "").strip()
    if not text or is_utc_text(text):
        return value, "utc"
    if _DATE.match(text):
        return value, "date"
    if not _OFFSET.search(text):
        return value, "left"                 # no offset written: which clock it was on is not known here
    moment = parse(text)
    if moment is None:
        return value, "left"
    return moment.astimezone(timezone.utc).isoformat(), "turned"


def run(ctx: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    with ctx.db.write() as conn:
        for table, column in COLUMNS:
            if not ctx.has_column(table, column):
                continue
            counts = {"turned": 0, "date": 0, "left": 0}
            changes: List[Tuple[str, int]] = []
            for row in conn.execute(f"SELECT rowid AS n, {column} AS v FROM {table} WHERE {column} IS NOT NULL "
                                    f"AND {column} != ''").fetchall():
                kept, how = _turned(row["v"])
                if how in counts:
                    counts[how] += 1
                if how == "turned":
                    changes.append((kept, row["n"]))
                elif how == "left" and len(ctx.notes) < 20:
                    ctx.notes.append(f"{table}.{column}: {str(row['v'])[:40]} left as it was")
            conn.executemany(f"UPDATE {table} SET {column} = ? WHERE rowid = ?", changes)
            out[f"{table}.{column}"] = counts
        # An item's `seen` - [[state id, when], ...] - the same.
        if ctx.has_column("state_items", "seen"):
            turned = 0
            changes = []
            for row in conn.execute("SELECT rowid AS n, seen FROM state_items WHERE seen LIKE '%-%'").fetchall():
                try:
                    pairs = json.loads(row["seen"] or "[]")
                except ValueError:
                    continue
                if not isinstance(pairs, list):
                    continue
                now = []
                changed = False
                for pair in pairs:
                    if isinstance(pair, list) and len(pair) == 2:
                        kept, how = _turned(pair[1])
                        if how == "turned":
                            pair, changed = [pair[0], kept], True
                    now.append(pair)
                if changed:
                    changes.append((json.dumps(now), row["n"]))
                    turned += 1
            conn.executemany("UPDATE state_items SET seen = ? WHERE rowid = ?", changes)
            out["state_items.seen"] = {"turned": turned}
    return out
