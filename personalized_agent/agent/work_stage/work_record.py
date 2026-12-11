"""A THING'S WORK RECORD (the user, 2026-12-01: "工作会话要有一个对外记录" - "每个 task 的 deliverable instruction 永远是一
个链接，但是东西是会变的"): what its work handed, across every run of its one session, and which of it no longer matters.

- WHAT IT HANDED is not copied here: each run keeps it as it is handed (its plan's `handed`, written at the call); the
  record reads every run of the thing in order, the same kind and title handed again in a later run in place of the
  earlier one.
- OBSOLETE, NOT REPLACED (the user: "不能是取代，而是 obsolete, 因为有些东西不一定被新的取代，但是他就是不重要了"): the work
  marks what no longer matters when it writes its summary (`deliverables_obsolete`), each with why - and may take the
  mark back. Only the marks are kept here (`deliverable_obsolete`, by run and place); nothing is deleted.
- ONE LINK PER THING: its panel opens the newest of what still matters (`newest`), every one of them listed there and the
  obsolete ones under them, folded.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..work.tools import ToolSpec

log = logging.getLogger(__name__)

TABLE = ("CREATE TABLE IF NOT EXISTS deliverable_obsolete (run TEXT NOT NULL, n INTEGER NOT NULL, why TEXT NOT NULL "
         "DEFAULT '', at TEXT NOT NULL DEFAULT '', PRIMARY KEY (run, n))")

OBSOLETE_SPEC = ToolSpec(
    "deliverables_obsolete",
    "MARK WHAT YOU HANDED THAT NO LONGER MATTERS - when you write your summary, look at what this thing's work handed "
    "(every run of it): a thing superseded, or simply of no use now (an old version's notes, a check done with, a "
    "draft not taken). Marked, it is folded away under its panel, said why - never deleted. `undo`: it matters again. "
    "Give each by its title as it was handed.",
    {"type": "object", "properties": {
        "titles": {"type": "array", "items": {"type": "string"},
                   "description": "the titles of the things handed, as they were handed"},
        "why": {"type": "string", "description": "why they no longer matter, in a line (e.g. \"0.0.12 is out\")"},
        "undo": {"type": "boolean", "description": "true: they matter again"}},
     "required": ["titles", "why"], "additionalProperties": False})


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _same(a: Any, b: Any) -> bool:
    return " ".join(str(a or "").split()).casefold() == " ".join(str(b or "").split()).casefold()


class WorkRecord:
    """What a thing's work handed, and what of it is obsolete. `runs_of(thing)`: its runs' ids, the oldest first;
    `run_of(run_id)`: a run's record (with its plan); `handed_of(run_id)`, given: its handed list alone, None for no
    such run - read in its place."""

    def __init__(self, db: Any, runs_of: Callable[[str], List[str]],
                 run_of: Callable[[str], Optional[Dict[str, Any]]],
                 handed_of: Optional[Callable[[str], Optional[List[Any]]]] = None) -> None:
        self.db, self.runs_of, self.run_of, self.handed_of = db, runs_of, run_of, handed_of
        self._made = False

    def _handed_of(self, run_id: str) -> List[Any]:
        """A run's handed list. ONLY THAT READ, WHERE IT CAN BE (the user, 2026-12-08: the Work list 1.1-1.4 s - a thing
        of 22 runs read whole, 17 MB with their logs, for their handed lists - "3个都改")."""
        if self.handed_of is not None:
            return list(self.handed_of(run_id) or [])
        return list(((self.run_of(run_id) or {}).get("plan") or {}).get("handed") or [])

    def _table(self) -> None:
        if not self._made and self.db is not None:
            self.db.execute(TABLE)
            self._made = True

    def _marks(self, runs: List[str]) -> Dict[Tuple[str, int], Dict[str, str]]:
        if self.db is None or not runs:
            return {}
        self._table()
        rows = self.db.query("SELECT * FROM deliverable_obsolete WHERE run IN (%s)" % ",".join("?" * len(runs)),
                             tuple(runs))
        return {(str(row["run"]), int(row["n"])): {"why": str(row["why"] or ""), "at": str(row["at"] or "")}
                for row in rows}

    def handed(self, thing: str) -> Dict[str, List[Dict[str, Any]]]:
        """{"current": [...], "obsolete": [...]} - each {run, n, kind, title, at} (an obsolete one with why and
        when), the oldest first; one of the same kind and title handed again in a later run in place of it."""
        runs = [str(one) for one in self.runs_of(thing) or [] if one]
        found: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for run_id in runs:
            for n, item in enumerate(self._handed_of(run_id)):
                if not isinstance(item, dict):
                    continue
                kind = str(item.get("kind") or "")
                title = str(item.get("title") or item.get("subject") or kind)[:200]
                key = (kind, " ".join(title.split()).casefold())
                found.pop(key, None)                                  # the later in its place, at the end
                found[key] = {"run": run_id, "n": n, "kind": kind, "title": title, "at": str(item.get("at") or "")}
                if item.get("special"):
                    found[key]["special"] = str(item["special"])         # the reviewer's last points (sessions.py)
        marks = self._marks(runs)
        current, obsolete = [], []
        for one in found.values():
            mark = marks.get((one["run"], one["n"]))
            (obsolete if mark else current).append(dict(one, **({"why": mark["why"], "marked_at": mark["at"]}
                                                                  if mark else {})))
        return {"current": current, "obsolete": obsolete}

    def newest(self, thing: str) -> Optional[Tuple[str, int]]:
        """Where its one link opens: the newest of what still matters - else the newest of all."""
        said = self.handed(thing)
        last = (said["current"] or said["obsolete"] or [None])[-1]
        return (last["run"], last["n"]) if last else None

    def mark(self, thing: str, titles: List[str], why: str, undo: bool = False) -> Dict[str, Any]:
        """`deliverables_obsolete`: each title of the thing's handed things marked obsolete (or not)."""
        if self.db is None:
            return {"error": "no record kept here"}
        why = " ".join(str(why or "").split())[:300]
        if not why and not undo:
            return {"error": "say why they no longer matter"}
        said = self.handed(thing)
        every = said["current"] + said["obsolete"]
        done, unknown = [], []
        self._table()
        for title in titles or []:
            hits = [one for one in every if _same(one["title"], title)]
            if not hits:
                unknown.append(str(title))
                continue
            for one in hits:
                if undo:
                    self.db.execute("DELETE FROM deliverable_obsolete WHERE run = ? AND n = ?", (one["run"], one["n"]))
                else:
                    self.db.execute("INSERT INTO deliverable_obsolete (run, n, why, at) VALUES (?, ?, ?, ?) "
                                    "ON CONFLICT(run, n) DO UPDATE SET why = excluded.why, at = excluded.at",
                                    (one["run"], one["n"], why, _now()))
                done.append(one["title"])
        out: Dict[str, Any] = {"marked" if not undo else "matters again": done}
        if unknown:
            out["not found"] = unknown
            out["its things, by title"] = [one["title"] for one in every]
        return out


__all__ = ["OBSOLETE_SPEC", "WorkRecord"]
