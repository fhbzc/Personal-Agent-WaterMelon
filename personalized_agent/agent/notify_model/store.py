"""THE NOTIFICATION MODEL'S OWN FOLDER (<data>/notify_model/) - in the application's data, never the user's.

    others.jsonl          what the heartbeat (and later the Society checker) handed over as "others": linked to no
    others_marks.jsonl    task, each with its source, time and evidence - and, beside it, which were taken
    decisions.jsonl       every decision of the model (or of the code, when the model could not be had), with why
    sent.jsonl            what went out: the card, its linked ids (project, to-dos, entry, reminder), its words
    held.jsonl            what did NOT go out at the last moment, and why (the check before sending, a duplicate)
    queue.json            what waits for the next report (merged into when a later notice is about the same thing)
    asks.json             the offline-done asks, one per to-do and deadline
    state.json            when the last report was made and told
    reports/<id>.json     each issue of the daily report, as it was made

Append-only files are never rewritten: what became of an entry is a later line.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

log = logging.getLogger(__name__)

OTHERS, OTHER_MARKS, DECISIONS, SENT, HELD = ("others.jsonl", "others_marks.jsonl", "decisions.jsonl", "sent.jsonl",
                                             "held.jsonl")
QUEUE, ASKS, STATE, REPORTS = "queue.json", "asks.json", "state.json", "reports"
#: The issues of the report kept (the oldest let go past this).
MOST_ISSUES = 60


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def moment(value: Any) -> Optional[datetime]:
    """Any time kept - a datetime or ISO words, with or without a zone - in UTC; None when none."""
    if isinstance(value, datetime):
        when = value
    else:
        text = str(value or "").strip()
        if not text:
            return None
        try:
            when = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when.astimezone(timezone.utc)


def _write(path: Path, text: str) -> None:
    """Written whole or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as out:
            out.write(text)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


class NotifyStore:
    """The folder, its files read and written."""

    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)
        self._lock = threading.RLock()

    # -- lines ---------------------------------------------------------------------------------------------------
    def append(self, name: str, record: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            self.folder.mkdir(parents=True, exist_ok=True)
            with open(self.folder / name, "a", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
                handle.flush()
        return record

    def lines(self, name: str, since: str = "") -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        try:
            with open(self.folder / name, encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        one = json.loads(line)
                    except ValueError:
                        continue                    # a line half written when the computer stopped
                    if isinstance(one, dict) and (not since or str(one.get("at") or "") >= since):
                        out.append(one)
        except OSError:
            return []
        return out

    # -- whole files ---------------------------------------------------------------------------------------------
    def read(self, name: str, empty: Any) -> Any:
        try:
            said = json.loads((self.folder / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return empty
        return said if isinstance(said, type(empty)) else empty

    def write(self, name: str, value: Any) -> None:
        with self._lock:
            _write(self.folder / name, json.dumps(value, ensure_ascii=False, indent=1, default=str))

    def change(self, name: str, empty: Any, how: Callable[[Any], Any]) -> Any:
        """Read, changed by `how` (which returns what it gives back), written - under the lock."""
        with self._lock:
            value = self.read(name, empty)
            out = how(value)
            self.write(name, value)
            return out

    # -- the "others" --------------------------------------------------------------------------------------------
    def add_other(self, record: Dict[str, Any]) -> Dict[str, Any]:
        record = dict(record, id=record.get("id") or new_id("ot"), at=record.get("at") or now_iso())
        return self.append(OTHERS, record)

    def others_waiting(self) -> List[Dict[str, Any]]:
        taken = {str(one.get("entry")) for one in self.lines(OTHER_MARKS)}
        return [one for one in self.lines(OTHERS) if str(one.get("id")) not in taken]

    def take_others(self, ids: Iterable[str], why: str = "") -> None:
        for ident in ids:
            self.append(OTHER_MARKS, {"entry": str(ident), "how": "taken", "why": str(why)[:300], "at": now_iso()})

    # -- the report's issues -------------------------------------------------------------------------------------
    @property
    def reports(self) -> Path:
        return self.folder / REPORTS

    def keep_issue(self, issue: Dict[str, Any]) -> None:
        with self._lock:
            _write(self.reports / f"{issue['id']}.json", json.dumps(issue, ensure_ascii=False, indent=1, default=str))
            kept = sorted(self.reports.glob("rep_*.json"), key=lambda path: path.stat().st_mtime)
            for old in kept[:-MOST_ISSUES]:
                try:
                    old.unlink()
                except OSError:
                    log.debug("an old issue of the report could not be let go", exc_info=True)

    def issues(self) -> List[Dict[str, Any]]:
        """Every issue kept, the newest first: {"id", "at", "since", "counts", "why"}."""
        out = []
        for path in self.reports.glob("rep_*.json") if self.reports.is_dir() else []:
            try:
                said = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(said, dict) and said.get("id"):
                out.append({key: said.get(key) for key in ("id", "at", "since", "counts", "why")})
        return sorted(out, key=lambda one: str(one.get("at") or ""), reverse=True)

    def issue(self, ident: str) -> Optional[Dict[str, Any]]:
        if not ident or any(ch in ident for ch in "/\\.") or not ident.startswith("rep_"):
            return None
        try:
            said = json.loads((self.reports / f"{ident}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return said if isinstance(said, dict) else None


__all__ = ["NotifyStore", "now_iso", "new_id", "moment", "OTHERS", "OTHER_MARKS", "DECISIONS", "SENT", "HELD",
           "QUEUE", "ASKS", "STATE"]
