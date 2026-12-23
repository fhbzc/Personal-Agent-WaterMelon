"""WHAT THE REFLECTION KEEPS, AND ITS READERS (2026-12-20). Files, in the reflection's own folder of the steps' store
(common/step_notes.py steps_root / "reflection"):

    days/<day>/          one folder a day the reflection read (the user's day, 06:00 to 06:00 on their clock)
        run.json         its steps: each done or failed, when, what it cost; its tries
        scenes_day.json  the day's scenes (the small model's), each with the records it rests on
        scenes_week.json the weekly review's scenes of the last 30 days (a weekly day only)
        week_piece.txt   the weekly portrait (a weekly day only)
        day_piece.txt    the portrait as it stands after the day
        people_day.json  the line and paragraph written of each person the day's scenes name
        people_week.json the same, of those the weekly scenes name (a weekly day only)
        bring_up.json    what the agent means to bring up with the user, and the chat notes written of it
    people.json          each person's line and paragraph as last written: {id: {name, line, paragraph, at, day}}
    state.json           the layers' spread (graph.py `spread`), the topic notes the reflection wrote

NONE OF IT IS IN THE SEARCH: what is searched stays the records themselves. The readers below are for the chat, the
glance and the agent's chats to call (`ReflectionMemory`)."""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set

from ...common.step_notes import steps_root
from . import people as P

FOLDER = "reflection"
DAYS = "days"
PEOPLE, STATE = "people.json", "state.json"
#: The contacts' names are read again after so many seconds.
NAMES_FOR = 600.0


def folder_of(data_dir: Any) -> Path:
    return steps_root(data_dir) / FOLDER


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _iso(at: Any) -> str:
    """A moment asked of, as UTC ISO - now when none."""
    if at is None:
        return now_iso()
    if isinstance(at, datetime):
        at = at if at.tzinfo else at.replace(tzinfo=timezone.utc)
        return at.astimezone(timezone.utc).isoformat(timespec="seconds")
    try:
        found = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
    except ValueError:
        return str(at)
    found = found if found.tzinfo else found.replace(tzinfo=timezone.utc)
    return found.astimezone(timezone.utc).isoformat(timespec="seconds")


def write_json(path: Path, value: Any) -> None:
    """Written whole, at once."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, path)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


class ReflectionMemory:
    """THE READERS: the portrait as it stood at a moment, a person's line and paragraph, the lines of several with
    what is open with each, the contacts a text names, what the agent means to bring up. `at` is any moment (a
    datetime or ISO; None: now) - what was written by then."""

    def __init__(self, data_dir: Any, db: Any) -> None:
        self.root = folder_of(data_dir)
        self.db = db
        self._names: Optional[Dict[str, Set[str]]] = None
        self._names_at = 0.0
        self._lock = threading.Lock()

    # -- the days -------------------------------------------------------------------------------------------------
    def day_folder(self, day: str) -> Path:
        return self.root / DAYS / day

    def days(self) -> List[str]:
        try:
            return sorted(p.name for p in (self.root / DAYS).iterdir() if p.is_dir())
        except OSError:
            return []

    def run_of(self, day: str) -> Dict[str, Any]:
        found = read_json(self.day_folder(day) / "run.json", {})
        return found if isinstance(found, dict) else {}

    def _written(self, step: str, at: Any) -> List[str]:
        """The days whose `step` was done by `at`, oldest first."""
        when = _iso(at)
        out = []
        for day in self.days():
            done = (self.run_of(day).get("steps") or {}).get(step) or {}
            if done.get("done") and str(done.get("at") or "") <= when:
                out.append(day)
        return out

    # -- the portrait ----------------------------------------------------------------------------------------------
    def portrait(self, at: Any = None) -> Optional[Dict[str, str]]:
        """THE PORTRAIT as it stood at `at`: {"text", "at" (when written), "day" (the day it was written after)} - None
        when none was written yet."""
        return self._piece("day_piece", at)

    def week_piece(self, at: Any = None) -> Optional[Dict[str, str]]:
        """The weekly portrait as it stood at `at` - None when none was written yet."""
        return self._piece("week_piece", at)

    def _piece(self, step: str, at: Any) -> Optional[Dict[str, str]]:
        days = self._written(step, at)
        if not days:
            return None
        day = days[-1]
        try:
            text = (self.day_folder(day) / f"{step}.txt").read_text(encoding="utf-8")
        except OSError:
            return None
        return {"text": text, "at": str(self.run_of(day)["steps"][step].get("at") or ""), "day": day}

    # -- the people -------------------------------------------------------------------------------------------------
    def people_notes(self, at: Any = None) -> Dict[str, Dict[str, Any]]:
        """Each person's line and paragraph as last written by `at`: {id: {name, line, paragraph, at, day}}."""
        if at is None:
            found = read_json(self.root / PEOPLE, {})
            return found if isinstance(found, dict) else {}
        out: Dict[str, Dict[str, Any]] = {}
        when = _iso(at)
        for day in self.days():
            steps = self.run_of(day).get("steps") or {}
            for step in ("people_day", "people_week"):
                done = steps.get(step) or {}
                if done.get("done") and str(done.get("at") or "") <= when:
                    got = read_json(self.day_folder(day) / f"{step}.json", {})
                    out.update((got or {}).get("people") or {})
        return out

    def person_note(self, person_id: str, at: Any = None) -> Optional[Dict[str, Any]]:
        """A person's line and paragraph: {"name", "line", "paragraph", "at", "day"} - None when none was written."""
        return self.people_notes(at).get(str(person_id))

    def whole(self, person_id: str, at: Any = None) -> Optional[str]:
        """A person's line and paragraph as one text (what read_found gives of a person)."""
        n = self.person_note(person_id, at)
        if not n:
            return None
        return f"{n.get('name', '')} ({person_id}), written {n.get('at', '')}\nline: {n.get('line', '')}\n\n{n.get('paragraph', '')}"

    def open_items(self, at: Any = None) -> Dict[str, List[str]]:
        """What is open with each person at `at`: {id: ["<day> <kind>: <text> (due ...)", ...]}."""
        return P.open_items(self.db, _iso(at))

    def people_lines(self, person_ids: Iterable[str], at: Any = None, shown: Optional[Set[str]] = None) -> List[str]:
        """Each person's line with what is open with them - those with no note, or in `shown` already, left out (and
        added to `shown`: given once a conversation). Under `HEAD` where given with records."""
        ids = list(person_ids)
        if not ids:
            return []
        return P.lines(ids, self.people_notes(at), self.open_items(at), shown)

    def names(self) -> Dict[str, Set[str]]:
        with self._lock:
            if self._names is None or time.monotonic() - self._names_at > NAMES_FOR:
                self._names = P.contacts(self.db)[1]
                self._names_at = time.monotonic()
            return self._names

    def named_in(self, text: str) -> List[str]:
        """The contacts a text names (their names, other names, what they are called)."""
        return P.named_in(text, self.names())

    def named_counts(self, text: str) -> Dict[str, int]:
        """How often each contact is named in a text, the most named first."""
        return P.named_counts(text, self.names())

    # -- what it means to bring up ----------------------------------------------------------------------------------------
    def bring_up(self, at: Any = None) -> Dict[str, Any]:
        """What the agent means to bring up, as the last review wrote it by `at`: {"items": [...], "at", "day"} - each
        item {name, what, why, when, until, people, note (its chat note's id)}; {} when none."""
        days = self._written("bring_up", at)
        if not days:
            return {}
        got = read_json(self.day_folder(days[-1]) / "bring_up.json", {}) or {}
        return {"items": got.get("items") or [], "at": got.get("at") or "", "day": days[-1]}


__all__ = ["ReflectionMemory", "folder_of", "read_json", "write_json", "write_text", "now_iso", "HEAD"]
HEAD = P.HEAD
