"""THE HAND-OFF QUEUE: what the work stage hands to the NOTIFICATION MODEL (the user, 2026-11-22, the redesign's
sections 3 and 4: "deliverable reports -> NOTIFICATION MODEL ... the one place deciding whether/when").

Kinds of entry, each a line of `handoff.jsonl`, APPEND ONLY (a third, "not_done", below with KINDS):

- "deliverable" - a work session's or a small item's REPORT: its status, the deliverable, where it is, what is left,
  and hints for the notification model (how urgent, its deadline, whether it waits for the user);
- "item" - a to-do the work stage does NOT work but whose time matters to the user, handed straight over: the
  user's own with a deadline ("a deadline only to the notification model"), one that is not the agent's to do and
  is time-bound, and - with Work sessions switched off - every open one.

What happens to an entry is a MARK (`marks.jsonl`, append only too): "taken" by the notification model (item 3,
not built yet - `pending` / `take` are its read API), "told" to the side panel in the meantime (deliverables only:
until the notification model exists each report is brought to the side panel the way finished work is told today),
"dropped" with why. An entry is never rewritten.

An "item" is handed once for the same to-do and the same reason (`key`): the next rounds see it is there already.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

log = logging.getLogger(__name__)

#: "not_done" (item 2b): a session's work the reviewer stopped - three fails at one checkpoint - with the work
#: instruction written for the user (its "instruction"): NOT DONE, FOR THE USER. Its fields are a deliverable
#: report's, its status "not done, for the user".
KINDS = ("deliverable", "item", "not_done")
#: What can be said of an entry, later.
MARKS = ("taken", "told", "dropped")
ENTRIES, MARK_FILE = "handoff.jsonl", "handoff_marks.jsonl"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class HandOff:
    """The queue, in the work stage's own folder."""

    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)
        self._lock = threading.RLock()

    # -- written ---------------------------------------------------------------------------------------------
    def _append(self, name: str, record: Dict[str, Any]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        with open(self.folder / name, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except OSError:                       # pragma: no cover - a file system that cannot
                pass

    def add(self, kind: str, entry: Dict[str, Any], key: str = "") -> Optional[Dict[str, Any]]:
        """ONE ENTRY HANDED OVER. `key`: an "item" handed for the same to-do and reason once - None when one with
        this key is there already (and not dropped)."""
        if kind not in KINDS:
            raise ValueError(f"not a kind of hand-off: {kind!r}")
        with self._lock:
            if key and any(one.get("key") == key and one.get("state") != "dropped" for one in self.entries()):
                return None
            record = dict(entry, id="ho_" + uuid.uuid4().hex[:12], kind=kind, at=_now())
            if key:
                record["key"] = key
            self._append(ENTRIES, record)
            return record

    def mark(self, entry_id: str, how: str, by: str = "", why: str = "") -> Dict[str, Any]:
        if how not in MARKS:
            raise ValueError(f"not a mark: {how!r} (one of {', '.join(MARKS)})")
        record = {"entry": str(entry_id), "how": how, "by": str(by or ""), "why": str(why or "")[:500],
                  "at": _now()}
        with self._lock:
            self._append(MARK_FILE, record)
        return record

    # -- read ------------------------------------------------------------------------------------------------
    @staticmethod
    def _lines(path: Path) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        try:
            with open(path, encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        one = json.loads(line)
                    except ValueError:
                        continue                  # a line half written when the computer stopped
                    if isinstance(one, dict):
                        out.append(one)
        except OSError:
            return []
        return out

    def entries(self, kinds: Sequence[str] = (), since: str = "") -> List[Dict[str, Any]]:
        """Every entry, oldest first, with its marks: "state" - the latest of taken / dropped, else "waiting";
        "told" - when it was told to the side panel."""
        marks: Dict[str, List[Dict[str, Any]]] = {}
        for one in self._lines(self.folder / MARK_FILE):
            marks.setdefault(str(one.get("entry")), []).append(one)
        wanted = set(kinds or ())
        out = []
        for one in self._lines(self.folder / ENTRIES):
            if wanted and one.get("kind") not in wanted:
                continue
            if since and str(one.get("at") or "") < since:
                continue
            mine = marks.get(str(one.get("id")), [])
            state = "waiting"
            for mark in mine:
                if mark.get("how") in ("taken", "dropped"):
                    state = mark["how"]
            told = next((mark.get("at") for mark in mine if mark.get("how") == "told"), "")
            out.append(dict(one, state=state, told=told or "", marks=mine))
        return out

    # -- THE NOTIFICATION MODEL'S READ API (item 3) -----------------------------------------------------------
    def pending(self, kinds: Sequence[str] = ()) -> List[Dict[str, Any]]:
        """What the notification model has not taken yet, oldest first."""
        return [one for one in self.entries(kinds) if one["state"] == "waiting"]

    def take(self, entry_ids: Iterable[str], by: str = "notification model") -> int:
        """Taken by the notification model: never given it again. How many were waiting."""
        waiting = {one["id"] for one in self.pending()}
        count = 0
        for ident in entry_ids:
            if str(ident) in waiting:
                self.mark(str(ident), "taken", by=by)
                count += 1
        return count

    def get(self, entry_id: str) -> Optional[Dict[str, Any]]:
        return next((one for one in self.entries() if one.get("id") == entry_id), None)

    def recent(self, most: int = 30) -> List[Dict[str, Any]]:
        return list(reversed(self.entries()))[:max(1, int(most))]


__all__ = ["HandOff", "KINDS", "MARKS"]
